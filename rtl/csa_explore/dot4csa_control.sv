`timescale 1ns/1ps

// Same hierarchy as the new counters, with the original grouping and arithmetic.
module dot4csa_control_wave (
    input logic clk, input logic [15:0] a, b, output logic [9:0] sum
);
    dot4csa_explore #(.BY_BIT(0), .COUNTER("serial")) dot (.*);
endmodule
