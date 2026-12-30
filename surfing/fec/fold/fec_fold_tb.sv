`timescale 1ps/1fs

module fec_fold_tb;
    logic clk = 0;
    logic rst, in_valid;
    logic [79:0] data;
    wire [5:0] present;
    wire [299:0] sums [0:5];
    int fd, log_fd, cycles, frames;

    for (genvar i = 0; i < 2; i++) begin : kernels
        fec_stream #(.PIPELINED(i)) original (
            .clk, .rst, .in_valid, .data, .out_valid(present[i]), .result(sums[i]));
        fec_stream2 #(.PIPELINED(i)) two (
            .clk, .rst, .in_valid, .data, .out_valid(present[i+2]), .result(sums[i+2]));
        fec_stream4 #(.PIPELINED(i)) four (
            .clk, .rst, .in_valid, .data, .out_valid(present[i+4]), .result(sums[i+4]));
    end

    initial begin
        fd = $fopen("../fec/fold/fold.hex", "r");
        log_fd = $fopen("fold.log", "w");
        if (!fd || !log_fd || $fscanf(fd, "%d", cycles) != 1 || cycles < 68)
            $fatal(1, "missing FEC input or log");
        for (int n = 0; n < cycles; n++) begin
            if ($fscanf(fd, "%b %b %h", rst, in_valid, data) != 3 ||
                    $isunknown({rst, in_valid, data}) || (n == 0 && !rst))
                $fatal(1, "bad FEC input at %0d", n);
            #750 clk = 1;
            #1;
            if ($isunknown(present)) $fatal(1, "unknown valid at %0d", n);
            $fwrite(log_fd, "%0d %02h", n, present);
            for (int k = 0; k < 6; k++) if (present[k]) begin
                if ($isunknown(sums[k])) $fatal(1, "unknown syndrome at %0d", n);
                $fwrite(log_fd, " %075h", sums[k]);
            end
            $fwrite(log_fd, "\n");
            if (present[5]) frames++;
            #749 clk = 0;
        end
        $fclose(fd);
        $fclose(log_fd);
        if (frames < 16) $fatal(1, "too few frames");
        $display("PASS fec_fold_tb frames=%0d", frames);
        $finish;
    end
endmodule
