read_liberty $env(LIB)
read_verilog $env(NETLIST)
link_design pair_io
set_cmd_units -time ns
# Probe individual delay arcs against ideal edges. The two-rate schedule
# combines the resulting setup and hold requirements in timing.py.
create_clock -name clk -period 10 [get_ports clk]
create_clock -name fast -period 10 [get_ports fast]
set_clock_transition 0.048 [all_clocks]
set_input_transition 0.048 [get_ports {a b sel}]
set_input_transition 0.090 [get_ports q]
set_load 0.006 [all_outputs]
set_input_delay 0 -clock clk [get_ports {a b sel q}]
set_output_delay 0 -clock fast [get_ports {drive}]
set_output_delay 0 -clock clk [get_ports {even odd}]
set fp [open delays.tsv w]
foreach spec {
    {a0/CLK launch/D} {b1/CLK_N launch/D} {b0/CLK b1/D} {sel launch/D}
    {launch/CLK drive} {q r0/D} {q r1/D} {r0/CLK_N p0/D}
} {
    lassign $spec start end
    if {[string first "/" $start] >= 0} {set from [get_pins $start]} else {set from [get_ports $start]}
    if {[string first "/" $end] >= 0} {set to [get_pins $end]} else {set to [get_ports $end]}
    foreach sense {min max} {
        foreach edge {rise fall} {
            set paths [find_timing_paths -from $from -${edge}_to $to -path_delay $sense]
            if {![llength $paths]} {error "no path $start $end $sense $edge"}
            set p [lindex $paths 0]
            set launch [expr {[string match "*/CLK_N" $start] ? 5000.0 : 0.0}]
            set arrival [expr {1e12 * [$p data_arrival_time]-$launch}]
            if {$sense eq "min" && $arrival > 9900} {set arrival [expr {$arrival-10000.0}]}
            set margin [expr {1e12 * [$p margin]}]
            puts $fp [join [list $start $end $sense $edge $arrival $margin] "\t"]
        }
    }
}
close $fp
report_checks -path_delay min_max -digits 6 -fields {slew cap} -group_count 12 -endpoint_count 4 > timing.rpt
report_check_types -max_slew -max_capacitance -violators > limits.rpt
report_pulse_width_checks -digits 6 > pulse.rpt
