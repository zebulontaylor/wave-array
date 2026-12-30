`timescale 1ns/1ps

module dot4cut_pipe (
    input  logic        clk,
    input  logic [15:0] a,
    input  logic [15:0] b,
    output logic [9:0]  sum
);
    logic [15:0] a_q, b_q;
    logic [7:0] product [0:3];
    logic [3:0] high_q [0:3];
    logic [5:0] low_sum, low_q, high_sum;

    for (genvar lane = 0; lane < 4; lane++) begin : gen_product
        assign product[lane] = a_q[4*lane +: 4] * b_q[4*lane +: 4];
        always_ff @(posedge clk)
            high_q[lane] <= product[lane][7:4];
    end

    // The low nibbles settle first. Their sum is at most 60, so only
    // two carry bits join the four high nibbles in the second stage.
    assign low_sum = product[0][3:0] + product[1][3:0]
                   + product[2][3:0] + product[3][3:0];
    assign high_sum = high_q[0] + high_q[1] + high_q[2] + high_q[3] + low_q[5:4];

    always_ff @(posedge clk) begin
        a_q <= a;
        b_q <= b;
        low_q <= low_sum;
        sum <= {high_sum, low_q[3:0]};
    end
endmodule
