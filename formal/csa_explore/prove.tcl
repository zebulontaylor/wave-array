foreach {top by_bit} {
    dot4csa_wave           0
    dot4csa_control_wave   0
    dot4csa_group_wave     1
    dot4csa_sym_wave       0
    dot4csa_group_sym_wave 1
    dot4csa_mux_wave       0
    dot4csa_group_mux_wave 1
} {
    yosys design -load sources
    yosys rename $top candidate
    yosys hierarchy -top candidate
    yosys proc
    yosys flatten
    yosys cd candidate

    # Expose the actual rows before optimization can trim constant bits.
    foreach row {s c} {
        for {set i 0} {$i < 4} {incr i} {
            if {$top eq "dot4csa_wave"} {
                set name [format {gen_pair[%d].gen_part[%d].%s0} [expr {$i/2}] [expr {$i%2}] $row]
            } else {
                set name [format {dot.gen_group[%d].%s} $i $row]
            }
            yosys rename $name g$i$row
        }
        if {$top eq "dot4csa_wave"} {
            yosys rename lo_$row p0$row
            yosys rename hi_$row p1$row
        } else {
            yosys rename "dot.gen_pair\[0\].$row" p0$row
            yosys rename "dot.gen_pair\[1\].$row" p1$row
        }
    }
    yosys expose w:g?s w:g?c w:p?s w:p?c
    yosys cd ..
    yosys design -copy-from sources check
    yosys chparam -set BY_BIT $by_bit check
    yosys prep -top check -flatten

    # Step 1 starts with arbitrary register values. At step 2 each of
    # the 16 products contributes once. Step 3 checks the captured sum.
    foreach signal {{first[0]} {first[1]} {first[2]} {first[3]} {second[0]} {second[1]}} {
        yosys sat -seq 2 -prove-skip 1 -prove $signal 1 -verify
    }
    yosys sat -seq 3 -prove-skip 2 -prove merge 1 -verify
    puts "$top passed"
}
