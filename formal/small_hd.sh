#!/usr/bin/env bash
set -euo pipefail

# The optional netlist pair checks that physical edits preserve the arithmetic.
# Liberty supplies Boolean functions only. This proof assumes synchronous clocks.
library=""
case $# in
    0) set -- "$(dirname "$0")/../rtl/small_hd.sv" ;;
    2) library="read_liberty -ignore_miss_func \"${SKY130HD:?set SKY130HD}/sky130_fd_sc_hd__tt_025C_1v80.lib\"" ;;
    *) echo "Usage: $0 [pipe.v wave.v]" >&2; exit 2 ;;
esac

yosys -Q -T -s /dev/stdin "$@" <<YOSYS
$library
read_verilog -sv -formal <<SV
module compare (
    input clk,
    input [11:0] a, b,
    output matches
);
    wire [7:0] pipe_result, wave_result, distance;
    reg [7:0] launch, one_cycle, two_cycles;

    small_hd_pipe pipe (.clk, .a, .b, .result(pipe_result));
    small_hd_wave wave (.clk, .a, .b, .result(wave_result));

    for (genvar i = 0; i < 4; i++) begin : reference
        assign distance[2*i +: 2] = {1'b0, a[3*i] != b[3*i]}
                                  + {1'b0, a[3*i+1] != b[3*i+1]}
                                  + {1'b0, a[3*i+2] != b[3*i+2]};
    end

    always @(posedge clk) begin
        launch <= distance;
        one_cycle <= launch;
        two_cycles <= one_cycle;
    end

    assign matches = (pipe_result == two_cycles) && (wave_result == one_cycle);
endmodule
SV

# Any three launches flush all prior state. Check both RTL latencies.
prep -top compare -flatten
sat -seq 4 -prove-skip 3 -prove matches 1 -verify -show-inputs -show-outputs
YOSYS
