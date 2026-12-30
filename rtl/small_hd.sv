`timescale 1ns/1ps

// Each three-bit group contributes its own Hamming distance. The carry and
// sum of a full adder give the exact two-bit count without a carry chain.
module small_hd_counts (
    input  logic [11:0] differences,
    output logic [7:0]  counts
);
    for (genvar lane = 0; lane < 4; lane++) begin : gen_lane
        logic [2:0] d;
        assign d = differences[3*lane +: 3];
        assign counts[2*lane] = ^d;
        assign counts[2*lane+1] = (d[0] & d[1]) | (d[1] & d[2]) | (d[0] & d[2]);
    end
endmodule

module small_hd_pipe (
    input  logic        clk,
    input  logic [11:0] a,
    input  logic [11:0] b,
    output logic [7:0]  result
);
    logic [11:0] a_q, b_q, differences_q;
    logic [7:0] counts;

    small_hd_counts reduce (.differences(differences_q), .counts);

    always_ff @(posedge clk) begin
        a_q <= a;
        b_q <= b;
        differences_q <= a_q ^ b_q;
        result <= counts;
    end
endmodule

module small_hd_wave (
    input  logic        clk,
    input  logic [11:0] a,
    input  logic [11:0] b,
    output logic [7:0]  result
);
    logic [11:0] a_q, b_q;
    logic [7:0] counts;

    small_hd_counts reduce (.differences(a_q ^ b_q), .counts);

    always_ff @(posedge clk) begin
        a_q <= a;
        b_q <= b;
        result <= counts;
    end
endmodule
