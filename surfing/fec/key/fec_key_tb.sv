`timescale 1ps/1fs

module fec_key_tb;
    logic clk = 0, rst, in_valid;
    logic [299:0] syndromes;
    wire out_valid, failed;
    wire [159:0] locator;
    wire [149:0] evaluator;
    wire [4:0] degree;
    int fd, log_fd, cycles, frames, seen;

    fec_key dut (.*);

    initial begin
        fd = $fopen("../fec/key/key.hex", "r");
        log_fd = $fopen("key.log", "w");
        if (!fd || !log_fd || $fscanf(fd, "%d %d", cycles, frames) != 2 || frames <= 0)
            $fatal(1, "missing key stimulus or log");
        for (int i = 0; i < cycles; i++) begin
            if ($fscanf(fd, "%b %b %h", rst, in_valid, syndromes) != 3 ||
                $isunknown({rst, in_valid, syndromes}) || (!i && !rst))
                $fatal(1, "bad key stimulus at edge %0d", i);
            #750 clk = 1;
            #749;
            if ($isunknown(out_valid) || (rst && out_valid))
                $fatal(1, "bad out_valid at edge %0d", i);
            if (out_valid) begin
                if ($isunknown({degree, failed, locator, evaluator}))
                    $fatal(1, "unknown key at edge %0d", i);
                $fdisplay(log_fd, "%0d %0d %0d %040h %038h",
                          i, failed, degree, locator, evaluator);
                seen++;
            end
            #1 clk = 0;
        end
        $fclose(fd);
        $fclose(log_fd);
        if (seen != frames)
            $fatal(1, "expected %0d keys, got %0d", frames, seen);
        $display("PASS fec_key_tb frames=%0d", seen);
        $finish;
    end
endmodule
