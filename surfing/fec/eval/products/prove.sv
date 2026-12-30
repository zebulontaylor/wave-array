// Arbitrary, independent operands can change on every edge.
module product_check(input wire clk, input wire [19:0] data, output wire ok);
    wire [9:0] a = data[9:0];
    wire [9:0] b = data[19:10];
    wire [9:0] p3, p5, p17, p15, m;
    wire [9:0] r3, r5, r17, r15, rm;
    fec_pow3_wave  p0(.clk, .data(a), .result(p3));
    fec_pow5_wave  p1(.clk, .data(a), .result(p5));
    fec_pow17_wave p2(.clk, .data(a), .result(p17));
    fec_pow15_wave p3x(.clk, .data(a), .result(p15));
    fec_mul2_wave  p4(.clk, .data, .result(m));

    fec_eval_mul #(.POWER(2))  m0(.clk, .lhs(a),  .rhs(a),  .q(r3));
    fec_eval_mul #(.POWER(4))  m1(.clk, .lhs(a),  .rhs(a),  .q(r5));
    fec_eval_mul #(.POWER(16)) m2(.clk, .lhs(a),  .rhs(a),  .q(r17));
    fec_eval_mul #(.POWER(4))  m3(.clk, .lhs(r3), .rhs(r3), .q(r15));
    fec_eval_mul #(.POWER(2))  m4(.clk, .lhs(a),  .rhs(b),  .q(rm));

    // A replacement captures one clock after launch. The decoder multiplier
    // captures after two clocks and its pair after five.
    reg [39:0] direct, pair;
    always @(posedge clk) begin
        direct <= {m, p3, p5, p17};
        pair <= {pair[29:0], p15};
    end
    assign ok = direct == {rm, r3, r5, r17} && pair[39:30] == r15;
endmodule
