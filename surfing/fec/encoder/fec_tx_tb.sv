`timescale 1ps/1fs

module fec_tx_tb;
    logic clk = 0, rst = 1, in_valid = 0, out_ready = 0;
    logic [79:0] data;
    wire in_ready, elastic_valid, wave_valid, pipe_valid;
    wire [79:0] elastic_result, wave_result, pipe_result;
    wire launch = in_valid && in_ready;

    fec_encode_elastic elastic(
        .clk, .rst, .in_valid, .in_ready, .data, .out_ready,
        .out_valid(elastic_valid), .result(elastic_result));
    fec_encode_stream wave(
        .clk, .rst, .in_valid(launch), .data, .out_valid(wave_valid), .result(wave_result));
    fec_encode_stream #(.PIPELINED(1)) pipeline(
        .clk, .rst, .in_valid(launch), .data, .out_valid(pipe_valid), .result(pipe_result));

`ifdef FEC_TX_PULSES
    wire pulse_valid;
    wire [79:0] feedback, pulse_result;
    wire [139:0] mapped;
    // The dual-rail output participates in every subsequent feedback step.
    fec_tx_core #(.LATENCY(2)) pulsed(
        .clk, .rst, .in_valid(launch), .data, .feedback, .mapped,
        .out_valid(pulse_valid), .result(pulse_result));
    fec_tx_tail_registered graph(.clk, .data(feedback), .result(mapped));
`endif

    int fd, log_fd, cycles, frames, beat;
    logic want_ready, want_elastic, want_stream;
    logic [79:0] queued, captured, pre_data;
    logic pre_valid, pre_ready;

    initial begin
        fd = $fopen("../fec/encoder/encoder.hex", "r");
        log_fd = $fopen("encoder.log", "w");
        if (!fd || !log_fd || $fscanf(fd, "%d", cycles) != 1 || cycles < 10000)
            $fatal(1, "bad TX fixture or log");
        #4000;
        for (int i = 0; i < cycles; i++) begin
            if ($fscanf(fd, "%b %b %b %h %b %b %h %b %h", rst, in_valid, out_ready, data,
                        want_ready, want_elastic, queued, want_stream, captured) != 9 ||
                $isunknown({rst, in_valid, out_ready, data, want_ready, want_elastic, queued,
                            want_stream, captured}) || (i == 0 && !rst))
                $fatal(1, "invalid TX fixture row %0d", i);

            // Sample the ready/valid bus before the active edge, even on stalls.
            #359;
            pre_ready = in_ready;
            pre_valid = elastic_valid;
            pre_data = elastic_valid ? elastic_result : 0;
            if ({pre_ready, pre_valid, pre_data} !== {want_ready, want_elastic, queued})
                $fatal(1, "elastic edge %0d got %b %b %h want %b %b %h", i,
                       pre_ready, pre_valid, pre_data, want_ready, want_elastic, queued);
            #1 clk = 1;
            #359;
            if (wave_valid !== want_stream || pipe_valid !== want_stream ||
                    (want_stream && (wave_result !== captured || pipe_result !== captured)))
                $fatal(1, "TX edge %0d got %b %h / %b %h want %b %h", i,
                       wave_valid, wave_result, pipe_valid, pipe_result, want_stream, captured);
`ifdef FEC_TX_PULSES
            if (pulse_valid !== want_stream || (want_stream && pulse_result !== captured) ||
                    (i >= 2 && ($isunknown(mapped) || mapped !== pipeline.mapped)))
                $fatal(1, "TX pulse or tail mismatch at edge %0d", i);
`endif
            $fdisplay(log_fd, "%0d %b %b %020h %b %020h", i, pre_ready, pre_valid, pre_data,
                      wave_valid, wave_valid ? wave_result : 80'b0);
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
        if (beat != 0 || !frames || elastic_valid || wave_valid || pipe_valid)
            $fatal(1, "incomplete TX drain");
`ifdef FEC_TX_PULSES
        #4000;
        if (graph.launches != cycles || graph.captures != cycles-2)
            $fatal(1, "unexpected TX pulse counts");
        for (int level = 0; level <= graph.dut.DEPTH; level++)
            if (graph.dut.checked[level] != cycles)
                $fatal(1, "missing TX pulse/spacer at level %0d", level);
        $display("PASS fec_tx_pulses launches=%0d", cycles);
`endif
        $fclose(fd);
        $fclose(log_fd);
        $display("PASS fec_tx_tb frames=%0d", frames);
        $finish;
    end
endmodule
