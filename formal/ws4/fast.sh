#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
yosys -q -p "read_verilog -sv -formal -D WS4_M2_FAST rtl/ws4/ws4_macro.sv rtl/ws4/ws4_m2_macro.sv rtl/ws4/ws4_m2_array.sv rtl/ws4/ws4_m2_fast_shell.sv formal/ws4/check_m2_array.sv formal/ws4/check_m2_fast.sv
prep -top check_m2_fast -flatten
opt
chformal -lower
dffunmap
write_smt2 -wires $tmp/fast.smt2"
yosys-smtbmc --noprogress -s bitwuzla -t 30 "$tmp/fast.smt2"
