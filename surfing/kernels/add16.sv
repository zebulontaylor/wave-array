`timescale 1ns/1ps

module add16 (
    input  logic [15:0] a,
    input  logic [15:0] b,
    output logic [16:0] sum
);
    assign sum = {1'b0, a} + {1'b0, b};
endmodule
