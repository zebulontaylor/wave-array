`timescale 1ns/1ps

module tiledcompact_wave (
    input  logic        clk,
    input  logic [31:0] rows,
    input  logic [31:0] cols,
    output logic [39:0] sums
);
    // Two dot products share each row and each column of launch flops.
    for (genvar r = 0; r < 2; r++) begin : gen_row
        for (genvar c = 0; c < 2; c++) begin : gen_col
            dot4compact_wave dot (
                .clk, .a(rows[16*r +: 16]), .b(cols[16*c +: 16]),
                .sum(sums[10*(2*r + c) +: 10])
            );
        end
    end
endmodule
