`timescale 1ns/1ps

module tiled_wave (
    input  logic        clk,
    input  logic [31:0] rows,
    input  logic [31:0] cols,
    output logic [39:0] sums
);
    // Each row and column drives two dot4_wave cones from one launch bank.
    logic [31:0] rows_q, cols_q;
    always_ff @(posedge clk) begin
        rows_q <= rows;
        cols_q <= cols;
    end

    for (genvar r = 0; r < 2; r++) begin : gen_row
        for (genvar c = 0; c < 2; c++) begin : gen_col
            logic [31:0] products;
            logic [9:0] next_sum;
            dot4_products multiply (
                .a(rows_q[16*r +: 16]), .b(cols_q[16*c +: 16]), .products
            );
            dot4_reduce reduce (.products, .sum(next_sum));
            always_ff @(posedge clk)
                sums[10*(2*r + c) +: 10] <= next_sum;
        end
    end
endmodule

module tiled_pipe (
    input  logic        clk,
    input  logic [31:0] rows,
    input  logic [31:0] cols,
    output logic [39:0] sums
);
    // Flattening merges the identical launch registers for each row and column.
    for (genvar r = 0; r < 2; r++) begin : gen_row
        for (genvar c = 0; c < 2; c++) begin : gen_col
            dot4cut_pipe dot (
                .clk, .a(rows[16*r +: 16]), .b(cols[16*c +: 16]),
                .sum(sums[10*(2*r + c) +: 10])
            );
        end
    end
endmodule
