# Select a clock from two delay taps

To program both period and capture phase, use the
[strobe controller](strobe/README.md).

[`wave_clock`](wave_clock.sv) probes the [routed delay sensor](../../wave-physical/sensor/delay_sensor_wave.v)
on a 10 ns reference and requests one of three periods from an external clock
source. Use the [preset selector](../../wave-eda/calibration/autotune.py) to
characterize those periods for the chosen tile layout. The controller receives
no corner label. The two-bit code indexes the source's preset table.

| Rising `taps[1:0]` | Falling `taps[1:0]` | `clk_code` | Requested period |
| --- | --- | --- | --- |
| `11` | `00` | 1 | Shortest |
| `01` | `10` | 2 | Middle |
| `00` | `11` | 3 | Longest |

Bit 0 is the near tap. Both the controller and sensor use rising edges of
`ref_clk`. When `probe` changes after edge `n`, the sensor launches at `n+1`
and captures the first reading at `n+2`. The controller registers the taps at
`n+3` and classifies them at `n+4`. At `n+8` it checks the sensor's fifth
capture. Both taps must have reached the new level by then. The initial low
level must also settle before the first rising probe.

Only the three pairs above pass. A reversed tap order, an unknown in a
checked sample in simulation, a failed settling check or disagreement
between the two edges sets `fault` and blocks startup. A consistent shift on
both edges can still match another pair. For example, if both near-tap edges
in the middle row arrive one cycle later, the readings select code 3.
The [three-corner measurements](../../wave-physical/sensor/results.json)
characterize discrete operating points. They do not bound continuous drift,
metastability or mismatch between sensor and arithmetic delays.

## Start and stop the tile

1. Assert synchronous active-high `rst` across at least one rising edge of
   **each** clock. Supply raw `tile_clk` edges to `wave_clock_bridge` during
   reset even if the normal source is parked. Meet reset timing in each
   domain. Ignore transfers on reset and discard outstanding work.
2. Start with `clk_locked=0`. The bridge resets to `drained=1`. After two
   synchronization edges and three eight-cycle intervals (low, high, low),
   `clk_req` rises on reference edge 26 if the readings pass. Read `clk_code`
   only on a request. It is stable before `clk_req` rises and throughout the
   request. If the source has its own control clock, synchronize the request
   there and meet the code bus setup and hold times.
3. Apply the requested preset without generating short pulses. Assert
   `clk_locked` only when the source can supply the requested clock. Hold lock
   and the period until release. After four reference edges with lock and
   idle high, including two synchronization stages, `run` rises. The bridge
   synchronizes `run` across two raw tile edges. Use `launch_enable` at the
   next rising tile edge to admit the first word.
4. To measure again, pulse `recalibrate` for one reference edge while `run`
   is high. The controller ignores pulses before `run` rises. If the bridge
   has yet to acknowledge its first launch with `drained=0`, the controller
   remembers the pulse and waits for that acknowledgment before lowering `run`.
   Continue accepting launches while `launch_enable` remains high. A last
   launch on edge `k` updates the tile result at `k+2`. The bridge raises
   `drained` after the consumer can read it on `k+3`.
5. When the controller observes the synchronized drain, it lowers `clk_req`.
   Finish the last full clock pulse, park the source and lower `clk_locked`.
   A fresh measurement starts automatically. Missing lock or acknowledgment
   leaves the controller waiting. Loss of lock during activity or drain
   stops `run`, freezes the request and sets `fault`. Discard that stream
   and reset both domains before restarting.

The bridge assumes a continuously available consumer. It cannot detect an
unread FIFO. The [integrated bench](../../wave-physical/closedloop/source.sv.in)
models the programmable source and admits complete clock pulses to the tile.
The RTL implements the control and drain logic only. The source and clock
gate need separate implementation and timing checks.

## Run the checks

From `wave-array`, use Yosys for the bounded proofs and the
[CAE launcher](../../wave-lab/README.md#run-vcs-on-cae) for simulation.

```sh
yosys -s calibration/check.ys
yosys -s calibration/interleaved.ys
../wave-lab/scripts/cae.sh wave-clock
```

* [`check.ys`](check.ys) checks 64 reference steps with arbitrary sensor and
  status inputs and subsequent resets. It also requires a request for each
  valid pair on schedule and checks the bridge separately for 16 tile steps.
  Expect five successful SAT proofs.
* [`interleaved.ys`](interleaved.ys) checks 100 clock-level steps. After
  a shared reset, either clock can pause or advance independently. The
  source can delay acknowledgment and retains lock until release. Expect
  a successful proof and a witness that fills the pipeline, drains and
  releases the clock. This checks digital ordering within the bound.
* [`wave_clock_tb.sv`](wave_clock_tb.sv) uses two clock rates and synthetic
  tap responses. It tests all binary sample pairs, unknowns, stuck levels,
  one-cycle shifts, interrupted probes, stale and lost lock, drain and
  restart. Look for `PASS wave_clock_tb` in the printed run directory's
  `summary.log`.
