`timescale 1ps/1fs

module rx_trial #(parameter integer PIPELINED = 0) (
    input wire clk,
    input wire [84:0] stimulus,
    output wire [87:0] response,
    output wire transfer_last
);
    wire rst, in_valid, out_ready;
    wire [1:0] inject;
    wire [79:0] data;
    assign {rst, in_valid, out_ready, inject, data} = stimulus;
    wire in_ready, out_valid, failed, last;
    wire [3:0] corrected;
    wire [79:0] result;

    fec_rx #(.PIPELINED(PIPELINED),
             .SYNDROME_LATENCY(fec_rx_config::LATENCY),
             .EVAL_LATENCY(fec_rx_config::LATENCY)) dut(
        .clk, .rst, .in_valid, .data, .in_ready, .out_valid, .out_ready,
        .result, .corrected, .failed, .last);

    // A clean word must be rejected on any of the three independent faults.
    always @(inject) begin
        case (inject)
            1: force dut.delta = 80'd1;
            2: force dut.root_count = 4'd1;
            3: force dut.eval_failed = 1'b1;
            default: begin
                release dut.delta;
                release dut.root_count;
                release dut.eval_failed;
            end
        endcase
    end
    always @(posedge clk) begin
        if (inject != 0 && dut.delta_valid !== 1'b1)
            $fatal(1, "injected a fault outside the evaluator stream");
        if (!rst && !out_valid && last)
            $fatal(1, "unqualified last");
    end

    assign response = {in_ready, out_valid && !rst,
                       out_valid && !rst ? {failed, corrected, last, result} : 86'd0};
    assign transfer_last = !rst && out_valid && out_ready && last;
endmodule

module fec_rx_tb;
    logic clk = 0;
    logic [84:0] sw, sp;
    logic [87:0] expected_w, expected_p;
    wire [87:0] wave, pipe;
    wire end_w, end_p;
    int fd, log_fd, cycles, frames_w, frames_p;
    rx_trial #(.PIPELINED(0)) w(clk, sw, wave, end_w);
    rx_trial #(.PIPELINED(1)) p(clk, sp, pipe, end_p);

    initial begin
        fd = $fopen("../fec/rx/rx.hex", "r");
        log_fd = $fopen("rx.log", "w");
        if (!fd || !log_fd || $fscanf(fd, "%d", cycles) != 1 || cycles < 68)
            $fatal(1, "missing decoder fixture or log");
        #3000;
        for (int i = 0; i < cycles; i++) begin
            if ($fscanf(fd, "%h %h %h %h", sw, sp, expected_w, expected_p) != 4 ||
                $isunknown({sw, sp, expected_w, expected_p}) || (!i && !(sw[84] && sp[84])))
                $fatal(1, "invalid decoder row %0d", i);
            // Sample the ready/valid transfers immediately before the active edge.
            #359;
            $fdisplay(log_fd, "%0d %022h %022h", i, wave, pipe);
            if (wave !== expected_w || pipe !== expected_p)
                $fatal(1, "cycle=%0d wave=%h expected=%h pipe=%h expected=%h",
                       i, wave, expected_w, pipe, expected_p);
            if (end_w) frames_w++;
            if (end_p) frames_p++;
            #1 clk = 1;
            #360 clk = 0;
        end
        if (!frames_w || frames_w != frames_p || wave[86] || pipe[86])
            $fatal(1, "decoder drain failed");
        $fclose(fd);
        $fclose(log_fd);
        $display("PASS fec_rx_tb frames=%0d", frames_w);
        $finish;
    end
endmodule
