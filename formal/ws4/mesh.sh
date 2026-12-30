#!/usr/bin/env bash
# Prove all four dot results once the fourth weight row reaches each group.
set -euo pipefail
cd "$(dirname "$0")/../.."
out=build/formal/ws4
mkdir -p "$out"
for group in 1 2 4; do
    model="$out/group$group.smt2"
    yosys -Q -p "
        read_verilog -sv -formal rtl/ws4/ws4_array.sv formal/ws4/mesh.sv
        chparam -set GROUP $group ws4_mesh_check
        prep -top ws4_mesh_check -flatten
        chformal -lower
        select -assert-count 1 t:\$assert
        select -assert-count 1 t:\$cover
        write_json $out/group$group.json
        write_smt2 $model
    " >"$out/group$group.log"
    echo "Checking ${group}x${group} groups"
    python3 -B formal/ws4/edges.py "$out/group$group.json" "$group"
    yosys-smtbmc -s bitwuzla --noprogress -c -t 17 "$model"
    yosys-smtbmc -s bitwuzla --noprogress --noincr --unroll -t 17 "$model"
done
