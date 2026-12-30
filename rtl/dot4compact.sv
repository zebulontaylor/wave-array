`timescale 1ns/1ps

// Each step consumes two or three bits of one weight. NEG marks an
// active-low column. The carry always uses the opposite polarity, so
// the next column can use it directly. LAST returns a positive sum bit.
module dot4compact_add #(
    parameter bit NEG = 0,
    parameter bit HALF = 0,
    parameter bit LAST = 0
) (
    input  wire a, b, c,
    output wire s, carry
);
`ifdef SKY130_COMPACT
    // Reuse a ^ b in the carry. The third input can arrive later than
    // the first pair and still reach both outputs in one gate.
    if (HALF) begin : half_add
        if (NEG) begin : neg
            if (LAST)
                sky130_fd_sc_hd__xor2_1 parity (.A(a), .B(b), .X(s));
            else
                sky130_fd_sc_hd__xnor2_1 parity (.A(a), .B(b), .Y(s));
            sky130_fd_sc_hd__nor2_1 high (.A(a), .B(b), .Y(carry));
        end else begin : pos
            sky130_fd_sc_hd__xor2_1  parity (.A(a), .B(b), .X(s));
            sky130_fd_sc_hd__nand2_1 high   (.A(a), .B(b), .Y(carry));
        end
    end else begin : full_add
        wire x;
        if (NEG) begin : neg
            sky130_fd_sc_hd__xnor2_1 pair_xor (.A(a), .B(b), .Y(x));
            sky130_fd_sc_hd__o22ai_1 high (.A1(a), .A2(b), .B1(x), .B2(c), .Y(carry));
        end else begin : pos
            sky130_fd_sc_hd__xor2_1 pair_xor (.A(a), .B(b), .X(x));
            sky130_fd_sc_hd__a22oi_1 high (.A1(a), .A2(b), .B1(x), .B2(c), .Y(carry));
        end
        if (NEG && !LAST)
            sky130_fd_sc_hd__xnor2_1 parity (.A(x), .B(c), .Y(s));
        else
            sky130_fd_sc_hd__xor2_1 parity (.A(x), .B(c), .X(s));
    end
`else
    wire [1:0] total = (a ^ NEG) + (b ^ NEG) + (HALF ? 1'b0 : (c ^ NEG));
    assign s = total[0] ^ (NEG && !LAST);
    assign carry = total[1] ^ !NEG;
`endif
endmodule

module dot4compact_wave (
    input  logic        clk,
    input  logic [15:0] a,
    input  logic [15:0] b,
    output logic [9:0]  sum
);
    logic [15:0] a_q, b_q;
    wire [9:0] d;
    always_ff @(posedge clk) begin
        a_q <= a;
        b_q <= b;
        sum <= d;
    end

    // pp[i][j][k] has weight 2**(i+j) in lane k. Even columns use
    // active-low bits up to the last adder of each column.
    wire [3:0] pp [0:3][0:3];
    for (genvar i = 0; i < 4; i++) begin : gen_a
        for (genvar j = 0; j < 4; j++) begin : gen_b
            for (genvar k = 0; k < 4; k++) begin : gen_lane
                localparam bit NEG = ((i + j) % 2 == 0);
`ifdef SKY130_COMPACT
                if (NEG)
                    sky130_fd_sc_hd__nand2_1 product (
                        .A(a_q[4*k+i]), .B(b_q[4*k+j]), .Y(pp[i][j][k]));
                else
                    sky130_fd_sc_hd__and2_1 product (
                        .A(a_q[4*k+i]), .B(b_q[4*k+j]), .X(pp[i][j][k]));
`else
                assign pp[i][j][k] = (a_q[4*k+i] & b_q[4*k+j]) ^ NEG;
`endif
            end
        end
    end

    // sN stays in column N. Each cN feeds column N+1. Reduce early
    // terms first and leave later carries on the third inputs.
    wire [0:0] s0;
    wire [1:0] c0;
    dot4compact_add #(.NEG(1), .HALF(1)) add0_0 (pp[0][0][0], pp[0][0][1], 1'b0, s0[0], c0[0]);
    dot4compact_add #(.NEG(1), .LAST(1)) add0_1 (pp[0][0][2], pp[0][0][3], s0[0], d[0], c0[1]);

    wire [3:0] s1;
    wire [4:0] c1;
    dot4compact_add #(.NEG(0), .HALF(1)) add1_0 (pp[0][1][0], pp[0][1][1], 1'b0, s1[0], c1[0]);
    dot4compact_add #(.NEG(0)) add1_1 (pp[0][1][2], pp[0][1][3], pp[1][0][0], s1[1], c1[1]);
    dot4compact_add #(.NEG(0)) add1_2 (pp[1][0][1], pp[1][0][2], pp[1][0][3], s1[2], c1[2]);
    dot4compact_add #(.NEG(0)) add1_3 (c0[0], s1[0], c0[1], s1[3], c1[3]);
    dot4compact_add #(.NEG(0), .LAST(1)) add1_4 (s1[1], s1[2], s1[3], d[1], c1[4]);

    wire [6:0] s2;
    wire [7:0] c2;
    dot4compact_add #(.NEG(1)) add2_0 (pp[0][2][0], pp[0][2][1], pp[0][2][2], s2[0], c2[0]);
    dot4compact_add #(.NEG(1)) add2_1 (pp[0][2][3], pp[1][1][0], pp[1][1][1], s2[1], c2[1]);
    dot4compact_add #(.NEG(1)) add2_2 (pp[1][1][2], pp[1][1][3], pp[2][0][0], s2[2], c2[2]);
    dot4compact_add #(.NEG(1)) add2_3 (pp[2][0][1], pp[2][0][2], pp[2][0][3], s2[3], c2[3]);
    dot4compact_add #(.NEG(1)) add2_4 (c1[0], c1[1], c1[2], s2[4], c2[4]);
    dot4compact_add #(.NEG(1)) add2_5 (s2[0], s2[1], s2[2], s2[5], c2[5]);
    dot4compact_add #(.NEG(1)) add2_6 (s2[3], c1[3], s2[4], s2[6], c2[6]);
    dot4compact_add #(.NEG(1), .LAST(1)) add2_7 (c1[4], s2[5], s2[6], d[2], c2[7]);

    wire [10:0] s3;
    wire [11:0] c3;
    dot4compact_add #(.NEG(0), .HALF(1)) add3_0 (pp[0][3][0], pp[0][3][1], 1'b0, s3[0], c3[0]);
    dot4compact_add #(.NEG(0)) add3_1 (pp[0][3][2], pp[0][3][3], pp[1][2][0], s3[1], c3[1]);
    dot4compact_add #(.NEG(0)) add3_2 (pp[1][2][1], pp[1][2][2], pp[1][2][3], s3[2], c3[2]);
    dot4compact_add #(.NEG(0)) add3_3 (pp[2][1][0], pp[2][1][1], pp[2][1][2], s3[3], c3[3]);
    dot4compact_add #(.NEG(0)) add3_4 (pp[2][1][3], pp[3][0][0], pp[3][0][1], s3[4], c3[4]);
    dot4compact_add #(.NEG(0)) add3_5 (pp[3][0][2], pp[3][0][3], s3[0], s3[5], c3[5]);
    dot4compact_add #(.NEG(0)) add3_6 (c2[0], c2[1], c2[2], s3[6], c3[6]);
    dot4compact_add #(.NEG(0)) add3_7 (c2[3], s3[1], s3[2], s3[7], c3[7]);
    dot4compact_add #(.NEG(0)) add3_8 (s3[3], s3[4], s3[5], s3[8], c3[8]);
    dot4compact_add #(.NEG(0)) add3_9 (c2[4], c2[5], s3[6], s3[9], c3[9]);
    dot4compact_add #(.NEG(0)) add3_10 (s3[7], s3[8], c2[6], s3[10], c3[10]);
    dot4compact_add #(.NEG(0), .LAST(1)) add3_11 (s3[9], c2[7], s3[10], d[3], c3[11]);

    wire [10:0] s4;
    wire [11:0] c4;
    dot4compact_add #(.NEG(1), .HALF(1)) add4_0 (pp[1][3][0], pp[1][3][1], 1'b0, s4[0], c4[0]);
    dot4compact_add #(.NEG(1)) add4_1 (pp[1][3][2], pp[1][3][3], pp[2][2][0], s4[1], c4[1]);
    dot4compact_add #(.NEG(1)) add4_2 (pp[2][2][1], pp[2][2][2], pp[2][2][3], s4[2], c4[2]);
    dot4compact_add #(.NEG(1)) add4_3 (pp[3][1][0], pp[3][1][1], pp[3][1][2], s4[3], c4[3]);
    dot4compact_add #(.NEG(1)) add4_4 (pp[3][1][3], c3[0], s4[0], s4[4], c4[4]);
    dot4compact_add #(.NEG(1)) add4_5 (c3[1], c3[2], c3[3], s4[5], c4[5]);
    dot4compact_add #(.NEG(1)) add4_6 (c3[4], c3[5], s4[1], s4[6], c4[6]);
    dot4compact_add #(.NEG(1)) add4_7 (s4[2], s4[3], s4[4], s4[7], c4[7]);
    dot4compact_add #(.NEG(1)) add4_8 (c3[6], c3[7], c3[8], s4[8], c4[8]);
    dot4compact_add #(.NEG(1)) add4_9 (s4[5], s4[6], s4[7], s4[9], c4[9]);
    dot4compact_add #(.NEG(1)) add4_10 (c3[9], s4[8], c3[10], s4[10], c4[10]);
    dot4compact_add #(.NEG(1), .LAST(1)) add4_11 (s4[9], c3[11], s4[10], d[4], c4[11]);

    wire [8:0] s5;
    wire [9:0] c5;
    dot4compact_add #(.NEG(0), .HALF(1)) add5_0 (pp[2][3][0], pp[2][3][1], 1'b0, s5[0], c5[0]);
    dot4compact_add #(.NEG(0)) add5_1 (pp[2][3][2], pp[2][3][3], pp[3][2][0], s5[1], c5[1]);
    dot4compact_add #(.NEG(0)) add5_2 (pp[3][2][1], pp[3][2][2], pp[3][2][3], s5[2], c5[2]);
    dot4compact_add #(.NEG(0)) add5_3 (c4[0], s5[0], c4[1], s5[3], c5[3]);
    dot4compact_add #(.NEG(0)) add5_4 (c4[2], c4[3], s5[1], s5[4], c5[4]);
    dot4compact_add #(.NEG(0)) add5_5 (s5[2], c4[4], s5[3], s5[5], c5[5]);
    dot4compact_add #(.NEG(0)) add5_6 (c4[5], c4[6], c4[7], s5[6], c5[6]);
    dot4compact_add #(.NEG(0)) add5_7 (s5[4], s5[5], c4[8], s5[7], c5[7]);
    dot4compact_add #(.NEG(0)) add5_8 (s5[6], c4[9], s5[7], s5[8], c5[8]);
    dot4compact_add #(.NEG(0), .LAST(1)) add5_9 (c4[10], s5[8], c4[11], d[5], c5[9]);

    wire [5:0] s6;
    wire [6:0] c6;
    dot4compact_add #(.NEG(1), .HALF(1)) add6_0 (pp[3][3][0], pp[3][3][1], 1'b0, s6[0], c6[0]);
    dot4compact_add #(.NEG(1)) add6_1 (pp[3][3][2], pp[3][3][3], c5[0], s6[1], c6[1]);
    dot4compact_add #(.NEG(1)) add6_2 (s6[0], c5[1], c5[2], s6[2], c6[2]);
    dot4compact_add #(.NEG(1)) add6_3 (s6[1], c5[3], c5[4], s6[3], c6[3]);
    dot4compact_add #(.NEG(1)) add6_4 (s6[2], c5[5], s6[3], s6[4], c6[4]);
    dot4compact_add #(.NEG(1)) add6_5 (c5[6], s6[4], c5[7], s6[5], c6[5]);
    dot4compact_add #(.NEG(1), .LAST(1)) add6_6 (c5[8], s6[5], c5[9], d[6], c6[6]);

    wire [1:0] s7;
    wire [2:0] c7;
    dot4compact_add #(.NEG(0)) add7_0 (c6[0], c6[1], c6[2], s7[0], c7[0]);
    dot4compact_add #(.NEG(0)) add7_1 (s7[0], c6[3], c6[4], s7[1], c7[1]);
    dot4compact_add #(.NEG(0), .LAST(1)) add7_2 (s7[1], c6[5], c6[6], d[7], c7[2]);

    wire [0:0] c8;
    dot4compact_add #(.NEG(1), .LAST(1)) add8_0 (c7[0], c7[1], c7[2], d[8], c8[0]);
    assign d[9] = c8[0];
endmodule
