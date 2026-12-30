`timescale 1ps/1fs

module fec_lane_tb;
    logic clk = 0, rst, in_valid;
    logic [79:0] data, error_mask;
    wire [79:0] tx_data, result;
    wire tx_valid, out_valid, failed, last, fault;
    wire [3:0] corrected;
    int fd, log_fd, cycles, frames;
    fec_lane dut(.*);

    initial begin
        fd = $fopen("../fec/rx_lane/lane.hex", "r");
        log_fd = $fopen("lane.log", "w");
        if (!fd || !log_fd || $fscanf(fd, "%d", cycles) != 1 || cycles < 10000)
            $fatal(1, "invalid lane fixture");
        for (int i = 0; i < cycles; i++) begin
            if ($fscanf(fd, "%b %b %h %h", rst, in_valid, data, error_mask) != 4 ||
                $isunknown({rst, in_valid, data, error_mask}) || (!i && !rst))
                $fatal(1, "invalid lane command at %0d", i);
            #753 clk = 1;
            #752;
            if ($isunknown({tx_valid, dut.channel_valid, dut.rx.syndrome_valid,
                            dut.rx.key_valid, dut.rx.evaluate_q, dut.rx.delta_valid,
                            dut.rx.verified, out_valid, last, fault}) || fault ||
                    (last && !out_valid))
                $fatal(1, "lane admission or control fault at %0d", i);
            // Log after nonblocking updates. The checker reconstructs each
            // timestamp independently from the input valid stream.
            if (tx_valid)
                $fdisplay(log_fd, "T %0d %020h", i, tx_data);
            if (dut.channel_valid)
                $fdisplay(log_fd, "C %0d %020h", i, dut.channel);
            if (dut.rx.syndrome_valid)
                $fdisplay(log_fd, "S %0d %075h", i, dut.rx.syndrome);
            if (dut.rx.key_valid)
                $fdisplay(log_fd, "K %0d %02h %b", i, dut.rx.degree, dut.rx.key_failed);
            if (dut.rx.evaluate_q)
                $fdisplay(log_fd, "A %0d", i);
            if (dut.rx.delta_valid)
                $fdisplay(log_fd, "D %0d %020h", i, dut.rx.delta);
            if (dut.rx.verified)
                $fdisplay(log_fd, "V %0d %075h", i, dut.rx.delta_syndrome);
            if (out_valid) begin
                $fdisplay(log_fd, "R %0d %b %h %b %020h", i, failed, corrected, last, result);
                if (last) frames++;
            end
            #1 clk = 0;
        end
        if (!frames || out_valid || tx_valid || dut.channel_valid || dut.rx.delta_valid)
            $fatal(1, "lane drain failed");
        $fclose(fd);
        $fclose(log_fd);
        $display("PASS fec_lane_tb frames=%0d", frames);
        $finish;
    end
endmodule
