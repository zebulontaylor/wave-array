`timescale 1ns/1ps

module dot4csa_wave (
    input  logic        clk,
    input  logic [15:0] a,
    input  logic [15:0] b,
    output logic [9:0]  sum
);
    logic [15:0] a_q, b_q;
    logic [9:0] s, c;
    logic [9:0] lo_s, lo_c, hi_s, hi_c;

    // Both output rows use the same weights. Shift each carry once here.
    function automatic logic [19:0] compress(input logic [9:0] x, y, z, w);
        logic [9:0] t, u;
        t = x ^ y ^ z;
        u = ((x & y) | (x & z) | (y & z)) << 1;
        compress[19:10] = t ^ u ^ w;
        compress[9:0] = ((t & u) | (t & w) | (u & w)) << 1;
    endfunction

    for (genvar bit_idx = 0; bit_idx < 4; bit_idx++) begin : gen_bit
        for (genvar lane = 0; lane < 4; lane++) begin : gen_lane
            wire [9:0] pp =
                ({6'b0, a_q[4*lane +: 4]} & {10{b_q[4*lane + bit_idx]}}) << bit_idx;
        end
    end

    // Group adjacent lanes and bit positions before merging their rows.
    for (genvar pair = 0; pair < 2; pair++) begin : gen_pair
        for (genvar part = 0; part < 2; part++) begin : gen_part
            wire [9:0] s0, c0;
            assign {s0, c0} = compress(
                gen_bit[2*part].gen_lane[2*pair].pp, gen_bit[2*part].gen_lane[2*pair+1].pp,
                gen_bit[2*part+1].gen_lane[2*pair].pp, gen_bit[2*part+1].gen_lane[2*pair+1].pp);
        end
    end

    assign {lo_s, lo_c} = compress(gen_pair[0].gen_part[0].s0, gen_pair[0].gen_part[0].c0,
                                  gen_pair[0].gen_part[1].s0, gen_pair[0].gen_part[1].c0);
    assign {hi_s, hi_c} = compress(gen_pair[1].gen_part[0].s0, gen_pair[1].gen_part[0].c0,
                                  gen_pair[1].gen_part[1].s0, gen_pair[1].gen_part[1].c0);
    assign {s, c} = compress(lo_s, lo_c, hi_s, hi_c);

    always_ff @(posedge clk) begin
        a_q <= a;
        b_q <= b;
        sum <= s + c;
    end
endmodule
