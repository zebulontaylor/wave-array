`timescale 1ps/1fs

module fec_roundtrip_tb;
`ifdef FEC_ROUNDTRIP_PROJECTED
    localparam int LOW_PS = 570, HIGH_PS = 380;
`else
    localparam int LOW_PS = 360, HIGH_PS = 360;
`endif
    logic clk = 0, rst, in_valid, inject;
    logic [79:0] data, error_mask;
    wire [79:0] feedback, encoded, result;
    wire [139:0] mapped;
    wire tx_valid, ready, out_valid, failed, last;
    wire [3:0] corrected;
    wire [79:0] channel = encoded ^ error_mask;

    // Every transmitted word depends on the pulse result in the feedback loop.
    fec_tx_core #(.LATENCY(2)) tx (
        .clk, .rst, .in_valid, .data, .feedback, .mapped,
        .out_valid(tx_valid), .result(encoded));
    fec_tx_tail_registered tail(.clk, .data(feedback), .result(mapped));
    fec_rx #(.SYNDROME_LATENCY(2), .EVAL_LATENCY(2)) rx (
        .clk, .rst, .in_valid(tx_valid), .in_ready(ready), .data(channel),
        .out_valid, .out_ready(1'b1), .result, .corrected, .failed, .last);

`ifndef FEC_ROUNDTRIP_PROJECTED
    // Check all levels after the final pulse has returned to the spacer.
`define CHECK_CONE(path) \
    if (path.captures < sent || path.launches < path.captures) \
        $fatal(1, "too few active captures"); \
    for (int k = 0; k <= path.dut.DEPTH; k++) \
        if (path.dut.checked[k] != path.launches) \
            $fatal(1, "missing pulse or spacer at level %0d", k);
`endif

    int fd, log_fd, cycles, frames, sent, faults;
    initial begin
        fd = $fopen("../fec/rx/roundtrip.hex", "r");
        log_fd = $fopen("roundtrip.log", "w");
        if (!fd || !log_fd || $fscanf(fd, "%d", cycles) != 1 || cycles < 68)
            $fatal(1, "missing round-trip stimulus or log");
        #4000;
        for (int i = 0; i < cycles; i++) begin
            if ($fscanf(fd, "%b %b %h %h %b", rst, in_valid, data, error_mask, inject) != 5 ||
                $isunknown({rst, in_valid, data, error_mask, inject}) || (!i && !rst))
                $fatal(1, "invalid round-trip row %0d", i);
            #(LOW_PS - 1);
            if (inject) begin
                // Corrupt the received low bit of S0 for the last mask chunk.
                // This must suppress an otherwise valid one-symbol repair.
                if (rx.check_correction.present[2] !== 1'b1 ||
                    rx.check_correction.partial[0] !== 1'b0)
                    $fatal(1, "fault missed the expected correction sample");
                force rx.check_correction.partial[0] = 1'b1;
                $fdisplay(log_fd, "F %0d", i);
                faults++;
            end
            if (!rst) begin
                if (ready !== 1'b1 || $isunknown({tx_valid, out_valid, last}))
                    $fatal(1, "unknown control or unexpected stall at %0d", i);
                if (tx_valid) begin
                    if ($isunknown({encoded, channel})) $fatal(1, "bad TX beat");
                    $fdisplay(log_fd, "T %0d %020h %020h", i, encoded, channel);
                    sent++;
                end
                if (out_valid) begin
                    if ($isunknown({failed, corrected, result})) $fatal(1, "bad RX beat");
                    $fdisplay(log_fd, "R %0d %b %h %b %020h", i, failed, corrected, last, result);
                    if (last) frames++;
                end else if (last)
                    $fatal(1, "invalid framing");
            end
            #1 clk = 1;
            #1;
            if (inject) release rx.check_correction.partial[0];
            #(HIGH_PS - 1) clk = 0;
        end
        #4000;
        if (tx_valid || out_valid || !frames || sent != frames*68 || faults != 1)
            $fatal(1, "incomplete round trip");
`ifndef FEC_ROUNDTRIP_PROJECTED
        `CHECK_CONE(tail)
        `CHECK_CONE(rx.check_input.gen_wave.kernel)
        `CHECK_CONE(rx.evaluate.gen_wave.kernel)
        `CHECK_CONE(rx.check_correction.gen_wave.kernel)
`endif
        $fclose(fd);
        $fclose(log_fd);
        $display("PASS fec_roundtrip_tb frames=%0d", frames);
        $finish;
    end
endmodule
