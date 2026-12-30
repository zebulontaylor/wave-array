`timescale 1ps/1fs

module fec_eval_tb;
    logic clk = 0, rst = 1, in_valid = 0;
    logic [159:0] locator;
    logic [149:0] evaluator;
    wire w_valid, p_valid, w_failed, p_failed;
    wire [79:0] w_delta, p_delta;
    wire [3:0] w_count, p_count;
    logic previous_valid;
    logic [84:0] previous;
    int fd, log_fd, cycles, frames, want_w, want_p, seen_w, seen_p;

    fec_eval #(.PIPELINED(0)) wave(.clk, .rst, .in_valid, .locator, .evaluator,
        .out_valid(w_valid), .delta(w_delta), .root_count(w_count), .failed(w_failed));
    fec_eval #(.PIPELINED(1)) pipe(.clk, .rst, .in_valid, .locator, .evaluator,
        .out_valid(p_valid), .delta(p_delta), .root_count(p_count), .failed(p_failed));

    initial begin
        fd = $fopen("../fec/eval/eval.hex", "r");
        log_fd = $fopen("eval.log", "w");
        if (!fd || !log_fd || $fscanf(fd, "%d %d %d %d", cycles, frames, want_w, want_p) != 4 ||
                !frames || want_w < 68*frames || want_p < 68*frames)
            $fatal(1, "missing correction stimulus or log");
        for (int i=0; i<cycles; i++) begin
            if ($fscanf(fd, "%b %b %h %h", rst, in_valid, locator, evaluator) != 4 ||
                    $isunknown({rst, in_valid, locator, evaluator}) || (i==0 && !rst))
                $fatal(1, "malformed correction input at %0d", i);
            #750 clk = 1;
            #749;
            if ($isunknown({w_valid, p_valid, w_failed, p_failed}) ||
                    (rst && (w_valid || p_valid)) || (!rst && p_valid !== previous_valid) ||
                    (w_failed && !w_valid) || (p_failed && !p_valid))
                $fatal(1, "invalid correction qualifiers at %0d", i);
            if (w_valid) begin
                if ($isunknown({w_delta, w_count})) $fatal(1, "unknown correction at %0d", i);
                $fdisplay(log_fd, "W %0d %h %0d %b", i, w_delta, w_count, w_failed);
                seen_w++;
            end
            if (p_valid) begin
                if ({p_delta, p_count, p_failed} !== previous)
                    $fatal(1, "misaligned corrections at %0d", i);
                $fdisplay(log_fd, "P %0d %h %0d %b", i, p_delta, p_count, p_failed);
                seen_p++;
            end
            previous_valid = w_valid;
            previous = {w_delta, w_count, w_failed};
            #1 clk = 0;
        end
        if (seen_w != want_w || seen_p != want_p)
            $fatal(1, "incomplete correction stream %0d %0d", seen_w, seen_p);
        $fclose(fd);
        $fclose(log_fd);
        $display("PASS fec_eval_tb frames=%0d", frames);
        $finish;
    end
endmodule
