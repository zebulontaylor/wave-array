`timescale 1ps/1fs

module fec_bank_tb;
    logic clk = 0, rst = 1, in_valid = 0;
    logic [1279:0] data, routed;
    wire [1199:0] wave, pipe;
    wire valid_wave, valid_pipe;
    logic previous;
    logic [1199:0] before_pipe;
    int fd, trace, cycles, count, count_pipe;
    fec_bank #(.PIPELINED(0)) a(.clk, .rst, .in_valid, .data, .out_valid(valid_wave), .result(wave));
    fec_bank #(.PIPELINED(1)) b(.clk, .rst, .in_valid, .data, .out_valid(valid_pipe), .result(pipe));

    initial begin
        fd = $fopen("../fec/bench/bank.hex", "r");
        trace = $fopen("bank.log", "w");
        if (!fd || !trace || $fscanf(fd, "%d", cycles) != 1 || cycles < 68)
            $fatal(1, "missing FEC bank stimulus or log");
        for (int i = 0; i < cycles; i++) begin
            if ($fscanf(fd, "%b%b%h", rst, in_valid, data) != 3 || $isunknown({rst, in_valid, data}))
                $fatal(1, "invalid bank row %0d", i);
            #750 clk = 1;
            #749;
            if ($isunknown({a.bank_valid, valid_wave, valid_pipe}) || a.bank_valid !== b.bank_valid ||
                    (rst && (valid_wave || valid_pipe)) || (!rst && valid_pipe !== previous))
                $fatal(1, "bank valid mismatch at %0d", i);
            routed = '0;
            for (int bank = 0; bank < 4; bank++) begin
                if (a.bank_valid[bank]) begin
                    routed[320*bank +: 320] = a.bank_data[320*bank +: 320];
                    if (routed[320*bank +: 320] !== b.bank_data[320*bank +: 320])
                        $fatal(1, "routing differs at %0d", i);
                end
            end
            $fdisplay(trace, "B %0d %h %h", i, a.bank_valid, routed);
            if (valid_wave) begin
                $fdisplay(trace, "W %0d %h", i, wave);
                count += 4;
            end
            if (valid_pipe) begin
                if (before_pipe !== pipe) $fatal(1, "bank return mismatch at %0d", i);
                $fdisplay(trace, "P %0d %h", i, pipe);
                count_pipe += 4;
            end
            previous = valid_wave;
            before_pipe = wave;
            #1 clk = 0;
        end
        if (!count || count_pipe != count) $fatal(1, "incomplete bank test");
        $fclose(trace);
        $fclose(fd);
        $display("PASS fec_bank_tb frames=%0d", count);
        $finish;
    end
endmodule
