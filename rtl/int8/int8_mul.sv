// Combinational region for the single-rail mapper. The surrounding PE owns capture.
module int8_mul (
    input  wire signed [7:0] a, b,
    output wire signed [15:0] product
);
    assign product = a * b;
endmodule
