# Program the capture clock from the delay sensor

[`wave_strobe_control`](wave_strobe_control.sv) uses the
[two-tap controller](../README.md) to select a source period and a
three-bit [strobe code](../../../wave-physical/strobe/README.md) together.
One program covers the three measured sensor readings. Each accepted word
is captured two cycles after launch, with the selected phase applied to
the capture clock.

## Generate the hardware

From `wave-array/`, use Python 3.10+ and the sibling checkouts. Compile the
generated `wave_strobe_presets.sv` with [`wave_clock.sv`](../wave_clock.sv)
and [`wave_strobe_control.sv`](wave_strobe_control.sv).

For an [integrated route](../../../wave-physical/strobe/integrate/README.md),
use the `joint` directory from the [wave flow](../../../wave-lab/scripts/waveflow.py).
This example uses `binary_dot_wave`.

```sh
joint=../wave-lab/build/waveflow_ID/binary_dot/round1/joint
python3 -B calibration/strobe/export.py "$joint/integrated.json" \
  "$joint/route/binary_dot_wave/routed.v" > wave_strobe_presets.sv
```

From `wave-physical/`, run `python3 -B -m strobe.integrate.drain "$joint/integrated.json"`
with the same `joint` path.
Connect `strobe_code` to the integrated top's `code` and the raw source
clock to both the top's `clk` and the controller's `launch_clk`.
The exporter checks the routed netlist hash, the selected clock reports
and the output timing window. It delays `drained` by one extra raw edge
when any preset needs four source edges for the last result to arrive.
Check the reported input and output windows for each preset. A later
drain acknowledgment does not extend the sampling window of a word.

For a separate strobe, use a sensor-indexed table from
[`programmable.py`](../../../wave-eda/calibration/programmable.py). The table
must match the measured strobe report. This version of the generated
module instantiates `wave_strobe` from the macro's `routed.v`. Drive
`source_clk` and connect its `launch_clk` and `capture_clk` outputs to the
respective register banks.

```sh
macro=../wave-physical/build/strobe/s4
table=../wave-lab/build/waveflow_ID/binary_dot/round1/programmable.json
python3 -B calibration/strobe/export.py "$table" "$macro/results.json" > wave_strobe_presets.sv
```

## Connect the source and monitor

1. Use a 10 ns `ref_clk` and connect `probe` and `taps[1:0]` to the
   [two-tap sensor](../../../wave-physical/sensor/README.md). Assert
   synchronous `rst` with the clock parked low and all taps settled.
   Supply launch clock edges during reset to initialize the bridge.
   Return the source to its parked state before releasing reset.
2. Assert `source_parked` only after the last falling edge has propagated
   through every tap, including unselected taps. Keep it high with
   `source_locked=0` until a request. The controller waits for that
   acknowledgment and a drained bridge before probing.
3. The controller registers `period_ps[14:0]` and `strobe_code[2:0]`
   together, then waits two reference cycles before asserting
   `source_req`. Use the requested period at 50% duty. Drop
   `source_parked` and assert `source_locked` when the clock is stable.
   Keep the clock running through startup and drain. Synchronize the
   request in the source domain and meet timing on the setting bus.
4. Accept one word on every rising launch edge with `launch_enable=1`.
   The consumer must accept every result. Pulse `recalibrate` for one
   reference edge during `run`. The controller lowers `source_req` only
   after the final word drains. Finish the last full pulse, clear
   `source_locked` and acknowledge parking. The next measurement starts
   automatically.

On invalid taps or loss of lock during activity, `fault` stays high
until reset. Discard the stream and park the source before resetting.
The controller assumes the external source can honor the requested
period, pulse widths and handshake. The timing reports cover the measured
clock and data paths. Check the source, controller and consumer separately.

## Run the regressions

From `wave-array/`, with the separate macro and table above and a matching
[routed sensor](../../../wave-physical/sensor/README.md), use a fresh gate
trial name.

```sh
../wave-lab/scripts/cae.sh wave-strobe-control
python3 -B calibration/strobe/prepare.py "$table" "$macro" \
  ../wave-physical/build/sensor/monitor1 strobe_example
../wave-lab/scripts/cae.sh wave-strobe strobe_example
```

The [RTL bench](wave_strobe_control_tb.sv) changes settings between bursts,
delays parking and tests the four-edge drain, early stop and invalid taps.
The [gate bench](wave_strobe_tb.sv) sweeps all eight codes on a 10 ns
source and uses the routed sensor for two starts at each corner.
It drives the probe halfway between reference edges. The external source
model waits 40.137 ns to lock and delays its parking acknowledgment.

The [preparation script](prepare.py) preserves each original SDF as
`raw_<corner>.sdf`. VCS cannot annotate an interconnect ending at the
macro's output port directly. The script adds that wire's rise and fall
delays to the corresponding final buffer arcs in the annotated SDF.
The [checker](check.py) compares all clock edges in `<corner>_events.log`
with the original SDF path sums. Expect three passing runs in
`summary.log`. These checks cover the standalone strobe, sensor and
handshakes. Use the integrated gate bench for arithmetic captures.
