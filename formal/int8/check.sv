`timescale 1ns/1ps

module int8_check #(
    parameter integer MUL_CYCLES = 2
) (
    input logic clk, rst, in_valid, in_first, in_last,
    input logic [15:0] a, b,
    output wire valid_ok, sums_ok
);
`ifdef INT8_FAST
    localparam int LATENCY = MUL_CYCLES + 15;
    localparam int WIDTH = 24;
`else
    localparam int WIDTH = 32;
`ifdef INT8_SLICED
    localparam int LATENCY = MUL_CYCLES + 10;
`else
    localparam int LATENCY = MUL_CYCLES + 3;
`endif
`endif
    wire out_valid;
    wire [4*WIDTH-1:0] sums;
    int8_array #(.MUL_CYCLES(MUL_CYCLES)) dut (.*);

    // Track the transaction at the array boundary, including bubbles.
    logic [LATENCY:0] valid, first, last;
    logic [LATENCY:0] resets;
    always_ff @(posedge clk) begin
        resets <= {resets[LATENCY-1:0], rst};
        valid <= rst ? '0 : {valid[LATENCY-1:0], in_valid};
        first <= {first[LATENCY-1:0], in_first};
        last <= {last[LATENCY-1:0], in_last};
    end

    logic [4*WIDTH-1:0] previous;
    always_ff @(posedge clk)
        previous <= sums;

    wire [3:0] sum_match;
    for (genvar i = 0; i < 4; i++) begin : gen_reference
        // Each lane sees its original input bytes after r+c clocks of skew.
        localparam int SKEW = i/2 + i%2;
        localparam int DELAY = LATENCY - SKEW;
        logic signed [7:0] row [0:SKEW], col [0:SKEW];
        logic signed [15:0] product [1:DELAY];
        always_ff @(posedge clk) begin
            row[0] <= a[8*(i/2) +: 8];
            col[0] <= b[8*(i%2) +: 8];
            for (int j = 1; j <= SKEW; j++) begin
                row[j] <= row[j-1];
                col[j] <= col[j-1];
            end
            product[1] <= row[SKEW] * col[SKEW];
            for (int j = 2; j <= DELAY; j++)
                product[j] <= product[j-1];
        end

        wire signed [WIDTH-1:0] term = product[DELAY];
        wire [WIDTH-1:0] prior = previous[WIDTH*i +: WIDTH];
        wire [WIDTH-1:0] updated = first[LATENCY] ? term : prior + term;
        wire [WIDTH-1:0] expected = (LATENCY == MUL_CYCLES+3 && resets[2]) ? 0 :
                                    valid[LATENCY] ? updated : prior;
        assign sum_match[i] = sums[WIDTH*i +: WIDTH] == expected;
    end

    assign valid_ok = out_valid == (valid[LATENCY] && last[LATENCY]);
    // Reset invalidates all pending digits. The first post-reset term
    // initializes each digit before the first observable result.
    assign sums_ok = (LATENCY == MUL_CYCLES+3 ? |resets[1:0] : |resets) || &sum_match;
endmodule
