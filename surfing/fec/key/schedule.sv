// Countdown and linear complexity reference, independent of field data.
// Yosys exposes the control registers and makes the discrepancy arbitrary.
module key_schedule (
    input wire clk, rst, in_valid,
    input wire [9:0] discrepancy
);
    wire busy, update, out_valid, failed;
    wire [4:0] round_idx, degree;
    wire [9:0] delta, scale;
    fec_key dut (.clk, .rst, .in_valid, .syndromes(300'b0), .out_valid,
                 .failed, .degree, .busy, .update, .round_idx, .delta,
                 .scale, .discrepancy);

    reg initialized = 0, due, nonzero;
    reg [5:0] remaining;
    reg [4:0] linear_complexity;
    wire [5:0] elapsed = 60 - remaining;
    wire [4:0] candidate = elapsed[5:1] + 1'b1 - linear_complexity;
    always @(posedge clk) begin
        initialized <= 1;
        if (!initialized)
            assume (rst);
        if (initialized) begin
            assert (out_valid == due);
            assert (busy == (remaining != 0));
            assert (remaining <= 60);
            assert (update == elapsed[0]);
            if (remaining != 0)
                assert (round_idx == elapsed[5:1]);
            if (elapsed[0])
                assert ((delta != 0) == nonzero);
            if (remaining != 0 || due) begin
                assert (linear_complexity <= elapsed[5:1]);
                assert (degree == linear_complexity);
                assert (failed == (linear_complexity >= 16));
                assert (scale != 0);
            end
        end
        due <= !rst && remaining == 1;
        if (rst) begin
            remaining <= 0;
        end else if (remaining != 0) begin
            remaining <= remaining - 1'b1;
            if (!elapsed[0])
                nonzero <= discrepancy != 0;
            else if (nonzero && candidate > linear_complexity)
                linear_complexity <= candidate;
        end else if (in_valid) begin
            remaining <= 60;
            linear_complexity <= 0;
        end
    end
endmodule
