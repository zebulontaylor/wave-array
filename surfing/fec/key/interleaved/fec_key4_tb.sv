`timescale 1ps/1fs

module fec_key4_tb;
    logic clk = 0, rst, in_valid, expected_ready;
    logic [299:0] syndromes;
    logic [7:0] in_tag;
    wire [7:0] out_tag;
    wire in_ready, out_valid, failed;
    wire [159:0] locator;
    wire [149:0] evaluator;
    wire [4:0] degree;
    int fd, log_fd, cycles, frames, seen;

    fec_key4 dut (.*);

    initial begin
        fd = $fopen("../fec/key4/key4.hex", "r");
        log_fd = $fopen("key4.log", "w");
        if (!fd || !log_fd || $fscanf(fd, "%d %d", cycles, frames) != 2 || frames <= 0)
            $fatal(1, "missing key4 stimulus or log");
        for (int i = 0; i < cycles; i++) begin
            if ($fscanf(fd, "%b %b %b %h %h", rst, in_valid, expected_ready, in_tag, syndromes) != 5 ||
                $isunknown({rst, in_valid, expected_ready, in_tag, syndromes}) || (!i && !rst))
                $fatal(1, "bad key4 stimulus at edge %0d", i);
            #749;
            if (in_ready !== expected_ready)
                $fatal(1, "bad in_ready at edge %0d", i);
            #1 clk = 1;
            #749;
            if ($isunknown(out_valid) || (rst && out_valid))
                $fatal(1, "bad out_valid at edge %0d", i);
            if (out_valid) begin
                if ($isunknown({degree, failed, locator, evaluator, out_tag}))
                    $fatal(1, "unknown key at edge %0d", i);
                $fdisplay(log_fd, "%02h %0d %0d %0d %040h %038h",
                          out_tag, i, failed, degree, locator, evaluator);
                seen++;
            end
            #1 clk = 0;
        end
        $fclose(fd);
        $fclose(log_fd);
        if (seen != frames)
            $fatal(1, "expected %0d keys, got %0d", frames, seen);
        $display("PASS fec_key4_tb frames=%0d", seen);
        $finish;
    end
endmodule
