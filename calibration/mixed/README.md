# Generate a decoder for a different four-tap monitor

[`check.py`](check.py) turns the approved capture histories from the
[mixed monitor tables](../../../wave-eda/calibration/pvt/mixed.py) into a
`PRESETS` parameter for [`pvt_decode`](../pvt/pvt_decode.sv). The
[probe and drain protocol](../pvt/README.md) stays the same. Multiple
layouts can use one decoder when they map every four-tap history to the
same code. Program the external source with the periods for the selected
layout.

The [mixed4r monitor](../../../wave-physical/pvt/monitor/mixed_r3.v)
produces eleven supported histories. For example, `3334` selects code 8.
That code requests 6800 ps for [tile_cm3100](../../../wave-eda/calibration/pvt/mixed4r/tile_cm3100.json),
7000 ps for [tile_r3](../../../wave-eda/calibration/pvt/mixed4r/tile_r3.json)
and 6100 ps for the [binary dot product](../../../wave-eda/calibration/pvt/mixed4r/binary_dot.json).
The two tile tables apply ±5% data delay variation and 20 ps additional
skew. The binary dot table uses nominal delays. The
[sensor](../../../wave-physical/pvt/monitor/mixed4r.json) has a separate
±0.6265% transit tolerance across the measured points.

From `wave-array`, compare the tables, run the bounded proofs and write
the two synthesizable files to a new directory.

```sh
tables=../wave-eda/calibration/pvt/mixed4r
python3 -B calibration/mixed/check.py "$tables/tile_cm3100.json" \
    "$tables/tile_r3.json" "$tables/binary_dot.json" --formal --write build/mixed4r
python3 -B -m unittest discover -s calibration/mixed
```

Omit `--write` to check without exporting the RTL. Use `--formal` for four
[Yosys proofs](../pvt/check.ys) against the generated decoder. The checker
expands each tap index into ten readings for the reference model. A passing
run prints one `PASS` line per table and four SAT successes. An infeasible
table, a duplicate code or reading, or a different code map stops the
export.

Compile the exported `pvt_decode.sv` and `wave_clock_pvt.sv` together.
Use [`wave_clock_bridge`](../wave_clock.sv) on the raw tile clock.
The controller checks only the observed samples. Verify clock periods
and sensor margins separately with the [timing analysis](../../../wave-eda/calibration/pvt/README.md).
