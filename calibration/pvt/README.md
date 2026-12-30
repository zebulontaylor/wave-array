# Select a clock from four tap histories

[`wave_clock_pvt`](wave_clock_pvt.sv) reads the [four-tap sensor](../../../wave-physical/pvt/monitor/short.v)
on a 10 ns reference. It checks when each tap changes during two rising and
two falling probes. Only the observed taps choose the code. The external
source uses `clk_code[3:0]` to look up one of nine periods for the
[compact tile](../../../wave-eda/calibration/pvt/table.json) or the
[binary dot product](../../../wave-eda/calibration/pvt/binary_dot.json).

## Read the probes

The controller holds each level for 13 reference clocks. For a probe change
at edge `n`, the sensor launches at `n+1` and captures reading `k` at
`n+1+k`. The controller registers it at `n+2+k` and checks it at `n+3+k`.
Each probe contributes ten consecutive readings, including the settled level.

Each [decoder](pvt_decode.sv) row packs five hexadecimal digits. The first
is the code and the next four are the first capture indices for taps 0
through 3, nearest first. For example, `20'h3_1122` requires rising
`taps[3:0]` of `0011` followed by nine `1111` readings. Falling taps must
give `1100` followed by nine `0000` readings. The second pair must agree.

Every observation eliminates rows that disagree, including unknown bits
in simulation. An unsettled initial low, an interrupted measurement or
anything other than one surviving row sets `fault` and blocks the request
until reset. Code zero is reserved.

Moving from one valid row to another requires changing at least one bit
on each probe. Any one, two or three flipped bits among the 160 checked
probe bits therefore cause a fault. Four correlated changes can select a
different row. In the [sensor mismatch test](../../../wave-eda/calibration/pvt/README.md#how-a-valid-reading-can-select-an-unsafe-period),
shortening sensor transit by 1.784% at SS, −40 °C and 1.44 V advances
tap 3 from capture 5 to 4. The index sequence changes from `3345` to
`3344`, selecting code 7 instead of 8. The previous selection has no
influence on a new measurement.

## Start and recalibrate

Use the [existing bridge and handshake](../README.md#start-and-stop-the-tile)
with the wider code bus and the following startup timing. Count from the
first reference edge out of reset with `drained=1` and `clk_locked=0`.

| Reference edge | Action |
| ---: | --- |
| 15 | Check the initial low level and raise `probe`. |
| 28, 41, 54 | Switch to low, high and low respectively. |
| 67 | Check the final falling reading. |
| 68 | Register the decoded code. |
| 69 | Raise `clk_req` if the check passed and the source remains parked. |

The source must hold its setting through lock, run and drain. Tap changes
while running do not retune the clock. Pulse `recalibrate` while `run` is
high to drain, release the request and measure again. The current operating
point must remain safe until the last result has drained.

## Check the controller

From `wave-array`, compare both tables or include Yosys.

```sh
python3 -B calibration/pvt/check.py
python3 -B calibration/pvt/check.py --formal
```

The [comparison](check.py) expands each capture index into ten readings and
checks both the hardware rows and the [independent history checker](formal.sv).
Expect four successful [SAT proofs](check.ys). They check the startup
decision for every binary tap history with a parked source, 90 steps of
request and drain safety with arbitrary inputs, a second independent
measurement after a stop and drain, and rejection of duplicate signatures.
The proofs operate on reference edges. They do not model tap apertures,
metastability or physical clock generation.
