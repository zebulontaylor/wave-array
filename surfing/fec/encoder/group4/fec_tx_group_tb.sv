`timescale 1ps/1fs

module fec_tx_group_tb;
    logic clk = 0, rst, in_valid, present;
    logic [79:0] data, answer;
    wire wave_valid, pipe_valid;
    wire [79:0] wave_result, pipe_result;
    fec_encode_group4 #(.PIPELINED(0)) wave(
        .clk, .rst, .in_valid, .data, .out_valid(wave_valid), .result(wave_result));
    fec_encode_group4 #(.PIPELINED(1)) pipeline(
        .clk, .rst, .in_valid, .data, .out_valid(pipe_valid), .result(pipe_result));

    int fd, log_fd, cycles, frames, beat;
    initial begin
        fd = $fopen("../fec/encoder/group4/encoder.hex", "r");
        log_fd = $fopen("group4.log", "w");
        if (!fd || !log_fd || $fscanf(fd, "%d", cycles) != 1 || cycles < 10000)
            $fatal(1, "bad group4 fixture or log");
        for (int i = 0; i < cycles; i++) begin
            if ($fscanf(fd, "%b %b %h %b %h", rst, in_valid, data, present, answer) != 5 ||
                $isunknown({rst, in_valid, data, present, answer}) || (i == 0 && !rst))
                $fatal(1, "invalid group4 fixture row %0d", i);
            #750 clk = 1;
            #749;
            if (wave_valid !== present || pipe_valid !== present ||
                    (present && (wave_result !== answer || pipe_result !== answer)))
                $fatal(1, "group4 edge %0d got %b %h / %b %h want %b %h", i,
                       wave_valid, wave_result, pipe_valid, pipe_result, present, answer);
            $fdisplay(log_fd, "%0d %b %020h", i, wave_valid, wave_valid ? wave_result : 80'b0);
            if (rst)
                beat = 0;
            else if (wave_valid) begin
                if (beat == 67) begin
                    frames++;
                    beat = 0;
                end else
                    beat++;
            end
            #1 clk = 0;
        end
        if (beat != 0 || !frames || wave_valid || pipe_valid)
            $fatal(1, "incomplete group4 drain");
        $fclose(fd);
        $fclose(log_fd);
        $display("PASS fec_tx_group_tb frames=%0d", frames);
        $finish;
    end
endmodule
