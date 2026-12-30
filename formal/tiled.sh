#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

yosys -Q -T -s /dev/stdin <<'YOSYS'
read_verilog -sv rtl/dot4.sv rtl/dot4cut.sv rtl/dot4csa.sv
read_verilog -sv rtl/dot4_tile.sv rtl/tiled.sv rtl/tiledcsa.sv
read_verilog -sv -formal <<SV
module compare (
    input clk,
    input [31:0] rows, cols,
    output matches
);
    wire [39:0] reference, pipe_sums, wave_sums, csa_sums;
    wire [39:0] csa_reference;
    reg [39:0] delayed_wave;

    dot4_tile reference_tile (
        .clk, .rst(1'b0), .in_valid(1'b1), .rows, .cols, .sums(reference)
    );
    tiled_pipe pipe (.clk, .rows, .cols, .sums(pipe_sums));
    tiled_wave wave (.clk, .rows, .cols, .sums(wave_sums));
    tiledcsa_wave csa (.clk, .rows, .cols, .sums(csa_sums));

    // dot4csa.ys proves each kernel against dot4_pipe. Check the
    // row and column wiring with independent operand selection here.
    for (genvar i = 0; i < 4; i++) begin
        wire [15:0] a = i < 2 ? rows[15:0] : rows[31:16];
        wire [15:0] b = i % 2 == 0 ? cols[15:0] : cols[31:16];
        dot4csa_wave csa_dot (.clk, .a, .b, .sum(csa_reference[10*i +: 10]));
    end

    // Only the proof delays the one-cycle wave RTL to match dot4_tile.
    always @(posedge clk)
        delayed_wave <= wave_sums;

    assign matches = (reference == delayed_wave) &&
                     (pipe_sums == reference) && (csa_sums == csa_reference);
endmodule
SV

# Three rising edges flush the arbitrary initial state of every data path.
prep -top compare -flatten
techmap
opt_merge
opt_clean
sat -seq 4 -prove-skip 3 -prove matches 1 -verify -show-inputs -show-outputs
YOSYS
