`timescale 1ps/1fs

module fec_sparse_tb;
    logic clk = 0, rst, in_valid;
    logic [159:0] locator;
    logic [149:0] evaluator;
    logic [85:0] expect_mask;
    logic expect_issue;
    wire [79:0] delta;
    wire [3:0] roots;
    wire valid, bad;
    fec_sparse #(.EXTRA(sparse_config::EXTRA)) direct(
        .clk, .rst, .in_valid, .locator, .evaluator,
        .out_valid(valid), .delta, .root_count(roots), .failed(bad));
    wire [85:0] mask = {valid, valid ? {bad, roots, delta} : 85'd0};
    wire issue = direct.correct.tag[0][8];
    wire [19:0] operands = {direct.correct.denominator, direct.correct.numerator};

    logic [84:0] stimulus;
    logic [87:0] expect_rx;
    wire [1:0] inject = stimulus[81:80];
    wire ready, present, failed, last;
    wire [79:0] result;
    wire [3:0] corrected;
    fec_rx #(.PIPELINED(1)) receiver(
        .clk, .rst(stimulus[84]), .in_valid(stimulus[83]), .data(stimulus[79:0]),
        .in_ready(ready), .out_valid(present), .out_ready(stimulus[82]),
        .result, .corrected, .failed, .last);
    wire [87:0] rx = {ready, present && !stimulus[84],
                     present && !stimulus[84] ? {failed, corrected, last, result} : 86'd0};

    // The original receiver must still reject a corrupted mask, root
    // count or failure flag, even when its key came from a clean word.
    always @(inject) begin
        case (inject)
            1: force receiver.delta = 80'd1;
            2: force receiver.root_count = 4'd1;
            3: force receiver.eval_failed = 1'b1;
            default: begin
                release receiver.delta;
                release receiver.root_count;
                release receiver.eval_failed;
            end
        endcase
    end

    int fd, log_fd, cycles, want_frames, frames, issues, outputs;
    logic [87:0] before_edge;
    logic [19:0] previous;
    initial begin
        fd = $fopen("../fec/sparse/sparse.hex", "r");
        log_fd = $fopen("sparse.log", "w");
        if (!fd || !log_fd || $fscanf(fd, "%d %d", cycles, want_frames) != 2 || cycles < 10000)
            $fatal(1, "invalid sparse fixture or log");
        #4000;
        for (int i = 0; i < cycles; i++) begin
            if ($fscanf(fd, "%b %b %h %h %h %b %h %h", rst, in_valid, locator, evaluator,
                        expect_mask, expect_issue, stimulus, expect_rx) != 8 ||
                $isunknown({rst, in_valid, locator, evaluator, expect_mask, expect_issue, stimulus, expect_rx}) ||
                (!i && !(rst && stimulus[84])))
                $fatal(1, "invalid sparse row %0d", i);
            #359;
            before_edge = rx;
            if (rx !== expect_rx)
                $fatal(1, "sparse RX edge %0d got %h want %h", i, rx, expect_rx);
            if (inject != 0 && receiver.delta_valid !== 1'b1)
                $fatal(1, "missing sparse RX mask at fault injection edge %0d", i);
            if (!stimulus[84] && present && stimulus[82] && last) frames++;
            #1 clk = 1;
            #359;
            if (mask !== expect_mask || issue !== expect_issue)
                $fatal(1, "sparse edge %0d mask %h issue %b expected %h %b",
                       i, mask, issue, expect_mask, expect_issue);
            if ($isunknown(operands) || (!rst && !issue && operands !== previous))
                $fatal(1, "idle divider changed operands at edge %0d", i);
            previous = operands;
            if (issue) issues++;
            if (valid) outputs++;
            $fdisplay(log_fd, "%0d %022h %b %022h", i, mask, issue, before_edge);
            #1 clk = 0;
        end
        if (frames != want_frames || !frames || !issues || outputs < 10000 || present || valid)
            $fatal(1, "incomplete sparse decoder drain");
        $display("SPARSE cycles=%0d output_beats=%0d issued=%0d", cycles, outputs, issues);
        $fclose(fd);
        $fclose(log_fd);
        $display("PASS fec_sparse_tb frames=%0d", frames);
        $finish;
    end
endmodule
