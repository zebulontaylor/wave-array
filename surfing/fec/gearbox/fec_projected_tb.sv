`timescale 1ps/1fs

module fec_projected_tx(
    input wire clk, rst, in_valid,
    input wire [79:0] data,
    output wire out_valid,
    output wire [79:0] result
);
    wire [79:0] feedback;
    wire [139:0] mapped;
    fec_tx_core #(.LATENCY(2)) encoder(.clk, .rst, .in_valid, .data, .feedback,
                                       .mapped, .out_valid, .result);
    fec_tx_tail_registered tail(.clk, .data(feedback), .result(mapped));
endmodule

module fec_projected_tb;
    logic clk = 0, rst, in_valid;
    logic [1279:0] data, error_mask;
    wire tx_valid, tx_last, out_valid, last, fault;
    wire [1279:0] tx_data, result;
    wire [15:0] corrected;
    wire [3:0] failed;
    fec_link dut(.*);

    // At +500 ps, sample every new input pair and the previous 300
    // output pairs at each syndrome kernel, before the storage register.
    wire [15:0] coincident;
    wire [1279:0] words;
    wire [4799:0] roots;
    genvar b, c;
    generate
        for (b=0; b<4; b=b+1) begin : bank
            for (c=0; c<4; c=c+1) begin : engine
`define SYN dut.rx.g_bank[b].g_word[c].g_rx.rx.check_input.gen_wave.kernel.dut.network
                assign coincident[4*b+c] = (&(`SYN.t[131:0] ^ `SYN.f[131:0])) &&
                                            (&(`SYN.sum_t ^ `SYN.sum_f));
                assign words[80*(4*b+c) +: 80] = `SYN.word;
                assign roots[300*(4*b+c) +: 300] = `SYN.sum_t;
`undef SYN
            end
        end
    endgenerate

    int fd, trace_fd, cycles, frames, probes;
    logic all_active, previous = 0;
    initial begin
        fd = $fopen("../fec/link_projected/link.hex", "r");
        trace_fd = $fopen("link.log", "w");
        if (!fd || !trace_fd || $fscanf(fd, "%d", cycles) != 1 || cycles < 1)
            $fatal(1, "cannot open link fixture or trace");
        #4000;
        for (int i=0; i<cycles; i++) begin
            if ($fscanf(fd, "%b %b %h %h", rst, in_valid, data, error_mask) != 4 ||
                $isunknown({rst, in_valid, data, error_mask}) || (!i && !rst))
                $fatal(1, "invalid link stimulus at %0d", i);
            if (i == 0) #569;
            else #449;
            all_active = !rst && (&dut.rx.launch);
            if (!rst && tx_valid)
                $fdisplay(trace_fd, "C %0d %h", i, dut.channel);
            #1 clk = 1;
            #379;
            if (fault !== 1'b0 || $isunknown({tx_valid, out_valid, tx_last, last}) ||
                (rst && (tx_valid || out_valid)) || (tx_last && !tx_valid) ||
                (last && !out_valid))
                $fatal(1, "link control error at %0d", i);
            if (tx_valid) begin
                if ($isunknown(tx_data)) $fatal(1, "unknown transmit data at %0d", i);
                $fdisplay(trace_fd, "T %0d %b %h", i, tx_last, tx_data);
            end
            if (out_valid) begin
                if ($isunknown({result, corrected, failed}))
                    $fatal(1, "unknown receive data at %0d", i);
                $fdisplay(trace_fd, "R %0d %b %h %h %h", i, last, corrected, failed, result);
                if (last) frames++;
            end
            #1 clk = 0;
            #120;
            if (all_active && previous) begin
                if (coincident !== 16'hffff || $isunknown({words, roots}))
                    $fatal(1, "missing overlap at %0d engines=%h", i, coincident);
                $fdisplay(trace_fd, "P %0d %h %h", i, words, roots);
                probes++;
            end
            previous = all_active;
        end
        #4000;
        if (!probes || !frames || tx_valid || out_valid)
            $fatal(1, "missing output or incomplete drain");
        $fclose(fd);
        $fclose(trace_fd);
        $display("PASS fec_projected_tb frames=%0d", frames);
        $finish;
    end
endmodule
