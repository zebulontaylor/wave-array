`timescale 1ns/1ps
`define INT8_FAST

// Each digit adds two bits per edge. The incoming carry belongs to the
// same term as the delayed product bits. Arithmetic wraps at 24 bits.
module int8_fast (
    input  logic clk, rst, valid, first, last,
    input  logic signed [15:0] product_q,
    output logic [23:0] sum,
    output logic done
);
    localparam int DIGITS = 12;
    wire signed [15:0] product [0:DIGITS-1];
    wire [DIGITS-1:0] active;
    wire [DIGITS:0] clear, carry;
    assign product[0] = product_q;
    assign active[0] = valid;
    assign clear[0] = valid && first;
    assign carry[0] = 1'b0;

    // A term accepted at n reaches the output at n+12. Reset discards
    // outstanding results. The next first term overwrites every digit.
    logic [DIGITS:0] finish;
    always_ff @(posedge clk)
        finish <= rst ? '0 : {finish[DIGITS-1:0], valid && last};
    assign done = finish[DIGITS];

    for (genvar i = 0; i < DIGITS; i++) begin : digit
        if (i != 0) begin : skew
            logic signed [15:0] shifted;
            logic enable;
            always_ff @(posedge clk) begin
                shifted <= $signed(product[i-1]) >>> 2;
                enable <= active[i-1];
            end
            assign product[i] = shifted;
            assign active[i] = enable;
        end

        // Mask each pair one edge before use to keep valid local.
        logic [1:0] term, acc;
        logic restart, next_carry;
        always_ff @(posedge clk) begin
            term <= active[i] ? product[i][1:0] : 2'b0;
            restart <= clear[i];
        end
        assign clear[i+1] = restart;
        wire [1:0] prior = restart ? 2'b0 : acc;
        always_ff @(posedge clk)
            {next_carry, acc} <= {1'b0, prior} + {1'b0, term} + carry[i];
        assign carry[i+1] = next_carry;

        // Align all digits with the most significant pair.
        if (i == DIGITS-1) begin : high
            assign sum[2*i +: 2] = acc;
        end else begin : align
            logic [1:0] delay_q [0:DIGITS-2-i];
            always_ff @(posedge clk) begin
                delay_q[0] <= acc;
                for (int j = 1; j < DIGITS-1-i; j++)
                    delay_q[j] <= delay_q[j-1];
            end
            assign sum[2*i +: 2] = delay_q[DIGITS-2-i];
        end
    end
endmodule
