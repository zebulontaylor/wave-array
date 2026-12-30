`timescale 1ns/1ps

module dot4 (
    input  logic [15:0] a,
    input  logic [15:0] b,
    output logic [9:0]  sum
);
    assign sum = (a[3:0]  * b[3:0]  + a[7:4]   * b[7:4])
               + (a[11:8] * b[11:8] + a[15:12] * b[15:12]);
endmodule
