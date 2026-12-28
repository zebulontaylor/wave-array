#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

yosys -Q -T -s /dev/stdin <<'YOSYS'
read_verilog -sv rtl/dot4.sv rtl/parity.sv
read_verilog -sv -formal <<SV
module compare (
    input clk,
    input [15:0] a, b,
    input [63:0] data,
    output matches
);
    wire [9:0] pipe_sum, wave_sum;
    wire pipe_parity, wave_parity;
    reg [9:0] delayed_sum;
    reg delayed_parity;

    dot4_pipe dot_pipe (.clk, .a, .b, .sum(pipe_sum));
    dot4_wave dot_wave (.clk, .a, .b, .sum(wave_sum));
    parity_pipe xor_pipe (.clk, .data, .result(pipe_parity));
    parity_wave xor_wave (.clk, .data, .result(wave_parity));

    always @(posedge clk) begin
        delayed_sum <= wave_sum;
        delayed_parity <= wave_parity;
    end

    assign matches = (pipe_sum == delayed_sum) && (pipe_parity == delayed_parity);
endmodule
SV

# Each SAT step advances one edge. Three edges flush arbitrary initial state.
prep -top compare -flatten
sat -seq 4 -prove-skip 3 -prove matches 1 -verify -show-inputs -show-outputs
YOSYS
