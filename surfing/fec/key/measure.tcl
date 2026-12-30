# Match the ideal clock, loading and transition constraints of the FEC
# front-end screen. Limit starts to registers so primary inputs cannot
# replace a recurrence path in the report.
read_liberty $env(LIB)
read_verilog mapped.v
link_design fec_key
set_cmd_units -time ns
create_clock -period 10 [get_ports clk]
set_clock_transition 0.048 [all_clocks]
set_input_transition 0.048 [all_inputs]
set_load 0.006 [all_outputs]
foreach limit {max_slew max_capacitance max_fanout} {
    report_check_types -$limit -violators -digits 7 -no_line_splits > $limit.rpt
}
report_pulse_width_checks -digits 7 -no_line_splits > pulse.rpt
report_check_types -min_period -digits 7 -no_line_splits > min_period.rpt
if {[file size min_period.rpt]} { error "unexpected Liberty minimum period constraint" }

set groups(D) {}
set groups(DE) {}
foreach pin [all_registers -data_pins] {
    set name [lindex [split [get_property $pin full_name] /] end]
    if {![info exists groups($name)]} { error "unexpected endpoint $name" }
    lappend groups($name) $pin
}
set fp [open endpoints.tsv w]
puts $fp "pin\tcount\tsense\tlaunch\tcapture\tarrival_ps\tcapture_ps\tmargin_ps\tslack_ps"
foreach name {D DE} {
    set pins $groups($name)
    foreach sense {min max} {
        report_checks -from [all_clocks] -to $pins -path_delay $sense \
            -format full_clock_expanded -digits 7 > ${name}_$sense.rpt
        set paths [find_timing_paths -from [all_clocks] -to $pins -path_delay $sense]
        if {[llength $paths] != 1} { error "missing or ambiguous $name $sense path" }
        set p [lindex $paths 0]
        set row [list $name [llength $pins] $sense]
        foreach pin {startpoint endpoint} {
            lappend row [get_property [get_property $p $pin] full_name]
        }
        foreach prop {data_arrival_time target_clk_delay margin slack} {
            lappend row [expr {1e12 * [$p $prop]}]
        }
        puts $fp [join $row "\t"]
    }
}
close $fp
