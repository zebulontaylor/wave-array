`timescale 1ns/1ps
`define INT8_SLICED

// Digit i processes term n on edge n+i. Its carry and the next digit of
// that same term arrive together. No carry crosses two digits in a cycle.
module int8_sliced (
    input  logic clk, rst, valid, first, last,
    input  logic signed [15:0] product_q,
    output logic [31:0] sum,
    output logic done
);
    wire [31:0] term [0:7];
    wire [7:0] clear;
    wire [8:0] carry;
    assign term[0] = valid ? {{16{product_q[15]}}, product_q} : 32'b0;
    assign clear[0] = valid && first;
    assign carry[0] = 1'b0;

    // Reset discards outstanding results. The first valid term of each
    // matrix overwrites every digit, including the first after a reset.
    logic [7:0] finish;
    always_ff @(posedge clk)
        finish <= rst ? '0 : {finish[6:0], valid && last};
    assign done = finish[7];

    for (genvar i = 0; i < 8; i++) begin : digit
        if (i != 0) begin : skew
            logic [31:0] shifted;
            logic restart;
            always_ff @(posedge clk) begin
                shifted <= term[i-1] >> 4;
                restart <= clear[i-1];
            end
            assign term[i] = shifted;
            assign clear[i] = restart;
        end

        logic [3:0] acc;
        logic next_carry;
        wire [3:0] prior = clear[i] ? 4'b0 : acc;
        always_ff @(posedge clk)
            {next_carry, acc} <= {1'b0, prior} + {1'b0, term[i][3:0]} + carry[i];
        assign carry[i+1] = next_carry;

        // Present all eight digits in the cycle that the top digit updates.
        if (i == 7) begin : high
            assign sum[4*i +: 4] = acc;
        end else begin : align
            logic [3:0] delay_q [0:6-i];
            always_ff @(posedge clk) begin
                delay_q[0] <= acc;
                for (int j = 1; j < 7-i; j++)
                    delay_q[j] <= delay_q[j-1];
            end
            assign sum[4*i +: 4] = delay_q[6-i];
        end
    end
endmodule
