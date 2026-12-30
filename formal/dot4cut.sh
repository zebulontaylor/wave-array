#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

yosys -Q -T -s /dev/stdin <<'YOSYS'
read_verilog -sv rtl/dot4.sv rtl/dot4cut.sv
read_verilog -sv -formal <<SV
module compare (
    input clk,
    input [15:0] a, b,
    output matches
);
    wire [9:0] pipe_sum, cut_sum;
    dot4_pipe reference (.clk, .a, .b, .sum(pipe_sum));
    dot4cut_pipe cut (.clk, .a, .b, .sum(cut_sum));
    assign matches = (pipe_sum == cut_sum);
endmodule
SV

# After three edges the initial state has flushed out of both kernels.
prep -top compare -flatten
sat -seq 4 -prove-skip 3 -prove matches 1 -verify -show-inputs -show-outputs
YOSYS
