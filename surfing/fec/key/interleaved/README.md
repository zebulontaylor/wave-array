# Four-context key solver

[fec_key4.sv](fec_key4.sv) accepts one RS(544,514) syndrome vector and its
8-bit tag whenever `in_valid && in_ready` is true at a rising edge. Hold
both inputs until acceptance. An accept at edge n permits another from
n+68 onward. The result and tag are valid for one clock **after edge
n+240**, for consumption at n+241. There is no output backpressure.
Synchronous active-high reset cancels pending requests, active jobs and
held responses. The [single-context interface](../README.md) defines the
syndrome, locator, evaluator, degree and overflow fields.

## Interleaving and storage

Four contexts circulate through the same 47 polynomial multipliers. Each
rotation performs half of a Berlekamp–Massey round. The first discrepancy
is S₀ because the initial locator is one, so the pipeline starts with the
first update. The 59 remaining half-steps take 236 clocks per context.

A continuous word stream arrives every 68 clocks, always at the same
phase of a four-clock rotation. The dispatcher assigns successive words
to successive phases. It starts each job one to four clocks after
acceptance. The result then waits three to zero clocks in a single
output register so each response is due exactly 240 clocks after
acceptance. At least 65 clocks separate raw results. One held response
therefore cannot overwrite another.

The first stage selects operands and starts the discrepancy dot product.
The second forms 31 unreduced products. The third reduces them and
combines the polynomial pair. The fourth closes the loop or initializes
a free context. The degree logic carries L and n − L. An update increments
the latter and exchanges the two on promotion. This implements L′ = n + 1
− L without a subtractor in the decision path.

Compared with the [60-clock solver](../README.md), responses have 180
additional clocks of latency. At 68 clocks per word, the base wave
[receiver](../../rx/README.md) needs seven reserved word slots instead of
five. Two extra raw-word slots cost 10,880 bits per engine. Two matching
mask slots add another 10,880 bits if allocated up front. The
[receiver variant](../../rx/key4.py) also supports delayed mask allocation
and a separate eight-slot configuration for registered evaluation.

## Verify

From `wave-array`, run

```sh
yosys -Q -s surfing/fec/key/product.ys
yosys -Q -s surfing/fec/key/interleaved/product.ys
yosys -Q -s surfing/fec/key/interleaved/schedule.ys
python3 -B surfing/fec/key/interleaved/negative.py
../wave-lab/scripts/cae.sh wave-fec-key4
```

The product checks compare the raw product and fold across a register
cut with the bit-serial field reference via the single-context multiplier.
The [schedule proof](schedule.sv) tracks the last four accepts by age.
After one reset, induction allows arbitrary requests, tags, resets and
discrepancies. It checks admission, phase and round assignment, degree,
overflow, context occupancy, tags, deadlines and cancellation. Expect five
counterexamples for deliberately corrupted RTL. The proofs cover arithmetic
primitives and control. The polynomial recurrence is checked end to end
by the [CAE bench](fec_key4_tb.sv) and the [independent oracle](../run.py).

The bench checks `in_ready` on every edge. Expect 221 tagged responses
and 27 canceled requests over 19,315 clocks. To recheck a saved trace,
run `python3 -B surfing/fec/key/interleaved/run.py --generate`, then
`python3 -B surfing/fec/key/interleaved/run.py --check build/vcs/run.NAME`
with the retrieved directory.

## Timing and area

From `wave-array` with [SKY130HD](../../../../../wave-physical/README.md)
set, run

```sh
python3 -B surfing/fec/key/interleaved/timing.py
python3 -B surfing/fec/key/interleaved/small.py
```

Both scripts use the [single-context timing assumptions](../README.md#tt-mapping-screen).
The private timing run renames the top to `fec_key` to reuse its path
checks. When composing mapped blocks, restore `fec_key4` to avoid a
module name collision. Outputs are in `build/fec/key4/map/`. The script
checks every non-buffer pin's driver and polarity against the original
sized map, treating matching flip-flops of different drive strengths as
the same function.

The ABC-sized map has two overloaded control nets. Adding 91 enable
buffers clears all reported electrical violations but still requires
1,509.471 ps at TT. Both alternatives use 7,405 flip-flops.

* The [balanced map](timing.json) rebuilds 14 additional high-fanout
  trees with at most seven loads per branch. It uses 260,855 µm².
* The [smaller map](small.json) keeps ABC's original data trees and
  replaces one `clkbuf_1` data repeater on the limiting path with a
  `buf_2`. It uses 255,935 µm².

The bounds below include a 20 ps guard. The same mapped netlist for a
given alternative is read at all three corners. Each reports zero slew,
capacitance and fanout violations.

| Map | Corner | Data period (ps) | Enable period (ps) | Minimum hold slack (ps) | Pulse period (ps) |
| --- | --- | ---: | ---: | ---: | ---: |
| Balanced | TT | 1,400.716 | 1,402.345 | 300.202 | 866 |
| Balanced | FF | 894.752 | 813.638 | 178.944 | 372 |
| Balanced | SS | 5,970.515 | 4,711.214 | 1,078.702 | 3,561 |
| Smaller | TT | 1,503.067 | 1,402.345 | 300.796 | 866 |
| Smaller | FF | 972.806 | 813.638 | 180.355 | 372 |
| Smaller | SS | 6,677.194 | 4,711.214 | 1,115.056 | 3,561 |

At TT, the balanced map has 103.535 ps of margin to 1,505.88 ps. The
smaller one leaves 2.813 ps. Both miss that target at SS. These are
ideal-clock, pre-placement register paths. They exclude external delays,
wiring and clock skew. Use the complete receiver for integration checks.
