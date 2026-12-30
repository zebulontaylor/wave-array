`timescale 1ns/1ps

module dot4csa_compress #(
    parameter COUNTER = "serial"
) (
    input  logic [9:0] x, y, z, w,
    output logic [9:0] s, c
);
    if (COUNTER == "serial") begin : gen_serial
        // The fourth row enters the second full adder directly.
        wire [9:0] t = x ^ y ^ z;
        wire [9:0] u = ((x & y) | (x & z) | (y & z)) << 1;
        assign s = t ^ u ^ w;
        assign c = ((t & u) | (t & w) | (u & w)) << 1;
    end else begin : gen_paired
        wire [9:0] p = x ^ y;
        wire [9:0] q = z ^ w;
        wire [9:0] g = x & y;
        wire [9:0] h = z & w;
        wire [9:0] parity = p ^ q;
        wire [9:0] t, carry;

        // Each column consumes the previous column's t. Only carry
        // goes to the next tier. Neither form of t depends on u.
        wire [9:0] u = t << 1;
        assign s = parity ^ u;
        assign c = carry << 1;

        if (COUNTER == "symmetric") begin : gen_symmetric
            assign t = g | h | (p & q);
            assign carry = (g & h) | (parity & u);
        end else begin : gen_mux
            wire [9:0] any_xy = x | y;
            assign t = h | (z & any_xy) | (w & any_xy);
            for (genvar i = 0; i < 10; i++) begin : gen_column
                assign carry[i] = parity[i] ? u[i] : g[i];
            end
        end
    end
endmodule

module dot4csa_explore #(
    parameter bit BY_BIT = 0,
    parameter COUNTER = "serial"
) (
    input  logic        clk,
    input  logic [15:0] a, b,
    output logic [9:0]  sum
);
    logic [15:0] a_q, b_q;
    wire [9:0] s, c;

    for (genvar j = 0; j < 4; j++) begin : gen_bit
        for (genvar lane = 0; lane < 4; lane++) begin : gen_lane
            wire [9:0] pp =
                ({6'b0, a_q[4*lane +: 4]} & {10{b_q[4*lane + j]}}) << j;
        end
    end

    // Each first tier group covers either one bit across all lanes
    // or two adjacent bits in each of two adjacent lanes.
    for (genvar group = 0; group < 4; group++) begin : gen_group
        wire [9:0] row [0:3];
        for (genvar i = 0; i < 4; i++) begin : gen_row
            localparam int J = BY_BIT ? group : 2*(group % 2) + i/2;
            localparam int LANE = BY_BIT ? i : 2*(group / 2) + i%2;
            assign row[i] = gen_bit[J].gen_lane[LANE].pp;
        end
        wire [9:0] s, c;
        dot4csa_compress #(.COUNTER(COUNTER)) first (
            .x(row[0]), .y(row[1]), .z(row[2]), .w(row[3]), .s, .c
        );
    end

    for (genvar pair = 0; pair < 2; pair++) begin : gen_pair
        wire [9:0] s, c;
        dot4csa_compress #(.COUNTER(COUNTER)) second (
            .x(gen_group[2*pair].s), .y(gen_group[2*pair].c),
            .z(gen_group[2*pair+1].s), .w(gen_group[2*pair+1].c), .s, .c
        );
    end

    dot4csa_compress #(.COUNTER(COUNTER)) merge (
        .x(gen_pair[0].s), .y(gen_pair[0].c),
        .z(gen_pair[1].s), .w(gen_pair[1].c), .s, .c
    );

    always_ff @(posedge clk) begin
        a_q <= a;
        b_q <= b;
        sum <= s + c;
    end
endmodule

module dot4csa_group_wave (
    input logic clk, input logic [15:0] a, b, output logic [9:0] sum
);
    dot4csa_explore #(.BY_BIT(1)) dot (.*);
endmodule

module dot4csa_sym_wave (
    input logic clk, input logic [15:0] a, b, output logic [9:0] sum
);
    dot4csa_explore #(.COUNTER("symmetric")) dot (.*);
endmodule

module dot4csa_group_sym_wave (
    input logic clk, input logic [15:0] a, b, output logic [9:0] sum
);
    dot4csa_explore #(.BY_BIT(1), .COUNTER("symmetric")) dot (.*);
endmodule

module dot4csa_mux_wave (
    input logic clk, input logic [15:0] a, b, output logic [9:0] sum
);
    dot4csa_explore #(.COUNTER("mux")) dot (.*);
endmodule

module dot4csa_group_mux_wave (
    input logic clk, input logic [15:0] a, b, output logic [9:0] sum
);
    dot4csa_explore #(.BY_BIT(1), .COUNTER("mux")) dot (.*);
endmodule
