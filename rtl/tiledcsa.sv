`timescale 1ns/1ps

module tiledcsa_wave (
    input  logic        clk,
    input  logic [31:0] rows,
    input  logic [31:0] cols,
    output logic [39:0] sums
);
    // As in tiled_pipe, synthesis merges the launch flops shared by each pair.
    for (genvar r = 0; r < 2; r++) begin : gen_row
        for (genvar c = 0; c < 2; c++) begin : gen_col
            dot4csa_wave dot (
                .clk, .a(rows[16*r +: 16]), .b(cols[16*c +: 16]),
                .sum(sums[10*(2*r + c) +: 10])
            );
        end
    end
endmodule
