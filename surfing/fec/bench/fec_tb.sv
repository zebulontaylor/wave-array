`timescale 1ps/1fs

module fec_tb;
    logic clk = 0, rst = 1, in_valid = 0;
    logic [79:0] data;
    wire [9:0] w4, w8, p4, p8;
    wire [299:0] w30, p30, sw, sp;
    wire w_valid, p_valid;
    logic [319:0] previous;
    logic [299:0] previous_frame;
    logic previous_valid;
    int fd, log_fd, frames, pipe_frames, cycles, count;

    fec4_wave a (.clk, .data(data[39:0]), .result(w4));
    fec4_pipe b (.clk, .data(data[39:0]), .result(p4));
    fec8_wave c (.clk, .data, .result(w8));
    fec8_pipe d (.clk, .data, .result(p8));
    fec8x30_wave e (.clk, .data, .result(w30));
    fec8x30_pipe f (.clk, .data, .result(p30));
    fec_stream #(.PIPELINED(0)) stream_wave (
        .clk, .rst, .in_valid, .data, .out_valid(w_valid), .result(sw));
    fec_stream #(.PIPELINED(1)) stream_pipe (
        .clk, .rst, .in_valid, .data, .out_valid(p_valid), .result(sp));

    initial begin
        fd = $fopen("../fec/bench/fec.hex", "r");
        log_fd = $fopen("fec.log", "w");
        if (!fd || !log_fd || $fscanf(fd, "%d", cycles) != 1 || cycles < 68)
            $fatal(1, "missing FEC stimulus or log");
        for (int i = 0; i < cycles + 6; i++) begin
            if (i < cycles) begin
                if ($fscanf(fd, "%b %b %h", rst, in_valid, data) != 3 ||
                        $isunknown({rst, in_valid, data}) || (i == 0 && !rst))
                    $fatal(1, "invalid FEC row %0d", i);
            end else begin
                rst = 0;
                in_valid = 0;
                data = '0;
            end
            #750 clk = 1;
            #749;
            // Every edge launches a kernel word, even a reset or gap in the stream.
            if (i >= 2 && i < cycles + 2) begin
                if ($isunknown({p30, p8, p4}) || {p30, p8, p4} !== previous ||
                        p8 !== p30[170 +: 10])
                    $fatal(1, "kernel mismatch launch=%0d pipe=%h wave=%h", i-2, {p30, p8, p4}, previous);
                $fdisplay(log_fd, "K %0d %h %h %h", i-2, p4, p8, p30);
                count++;
            end
            previous = {w30, w8, w4};
            if ($isunknown({w_valid, p_valid}) || (rst && (w_valid || p_valid)) ||
                    (!rst && p_valid !== previous_valid))
                $fatal(1, "stream valid mismatch at %0d", i);
            if (w_valid) begin
                if ($isunknown(sw)) $fatal(1, "unknown wave syndrome");
                $fdisplay(log_fd, "W %0d %h", i, sw);
                frames++;
            end
            if (p_valid) begin
                if (sp !== previous_frame) $fatal(1, "pipe syndrome mismatch at %0d", i);
                $fdisplay(log_fd, "P %0d %h", i, sp);
                pipe_frames++;
            end
            previous_valid = w_valid;
            previous_frame = sw;
            #1 clk = 0;
        end
        if (count != cycles || !frames || pipe_frames != frames)
            $fatal(1, "incomplete FEC kernel or frame stream");
        $fclose(fd);
        $fclose(log_fd);
        $display("PASS fec_tb cycles=%0d frames=%0d", count, frames);
        $finish;
    end
endmodule
