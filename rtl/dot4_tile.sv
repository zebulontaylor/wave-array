`timescale 1ns/1ps

module dot4_tile #(
    parameter bit PIPELINED = 1'b1,
    parameter int unsigned VALID_LATENCY = PIPELINED ? 2 : 1
) (
    input  logic        clk,
    input  logic        rst,
    input  logic        in_valid,
    input  logic [31:0] rows,
    input  logic [31:0] cols,
    output logic        out_valid,
    output logic [39:0] sums
);
    for (genvar row = 0; row < 2; row++) begin : gen_row
        for (genvar col = 0; col < 2; col++) begin : gen_col
            localparam int OFFSET = 10 * (2*row + col);

            if (PIPELINED) begin : gen_pipe
                dot4_pipe dot (
                    .clk,
                    .a(rows[16*row +: 16]),
                    .b(cols[16*col +: 16]),
                    .sum(sums[OFFSET +: 10])
                );
            end else begin : gen_wave
                dot4_wave dot (
                    .clk,
                    .a(rows[16*row +: 16]),
                    .b(cols[16*col +: 16]),
                    .sum(sums[OFFSET +: 10])
                );
            end
        end
    end

    // Bit 0 follows the launch edge. Only validity needs to be flushed.
    logic [VALID_LATENCY:0] valid_q;

    always_ff @(posedge clk) begin
        if (rst)
            valid_q <= '0;
        else
            valid_q <= {valid_q[VALID_LATENCY-1:0], in_valid};
    end

    assign out_valid = valid_q[VALID_LATENCY];
endmodule
