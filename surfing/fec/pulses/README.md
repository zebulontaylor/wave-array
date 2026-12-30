# Exercise overlapping FEC pulse graphs

The [adapter](adapter.py) turns a registered XOR map into an event
model with positive `fire`, packed input `word` and dual-rail outputs
`one` and `zero`. It checks the registered RTL, runs the linear mapper
with relay scheduling and transmitter duplication, and requires the
packed pins to match `data` and `result` in increasing bit order.
The compiler checks affine coefficients, cell SAT and launch equivalence.
Each generated model retains the relay, XOR and three-input XOR stages
of the selected graph.

## Send consecutive words

From `wave-array`, use Python 3.10+, Yosys and the sibling checkouts.

```sh
python3 -B surfing/fec/pulses/test_adapter.py
python3 -B surfing/fec/pulses/emit.py --out build/fec/pulses
python3 -B surfing/fec/pulses/emit.py --out build/fec/pulses --check
../wave-lab/scripts/cae.sh wave-fec-pulses full
```

The [generator](emit.py) writes `cones.sv` and `hashes.json`.
The [testbench](../bench/fec_pulses_tb.sv) evaluates the three
[syndrome kernels](../syndrome/generate.py) on the same words, once
at a 720 ps launch interval and once at 420 ps. The short kernels
evaluate root 17. The 300-bit output packs roots 0 through 29 with
root 0 at the low end. Each 10-bit symbol enters low lane first.

| Model | Bits in → out | Physical input pairs | Cells | Levels | First output after fire | Words in flight at 720 / 420 ps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `fec4_pulses` | 40 → 10 | 52 | 80 | 4 | 448 ps | 1 / 2 |
| `fec8_pulses` | 80 → 10 | 112 | 176 | 5 | 560 ps | 1 / 2 |
| `fec8x30_pulses` | 80 → 300 | 132 | 7,031 | 9 | 1,008 ps | 2 / 3 |

The in-flight count includes a word from its first launch edge until
the leading edge reaches the final level. For the 30-root chunk, at
975 ps after the first of three dense launches, level 0 carries the
third word, level 4 the second and level 8 the first. The bench checks
all three assist taps together and compares the results against
[independent field arithmetic](../bench/run.py).

Start with `fire=0` long enough to clear all stages. The bench uses
3,000 ps. Drive each known word before its launch. Keep it stable for
the full 270 ps high interval and allow at least 150 ps low. Each stage
uses 112 ps of symmetric inertial delay. Sample `one` at
`DEPTH * PITCH_PS + WIDTH_PS / 2` after the rising edge.
At that instant `zero` must be its complement. The
[monitor](../../../../wave-eda/surfing/defer/monitored.py) checks
every physical pair at each local midpoint, checks the spacer 210 ps
later and increments `checked[level]`. Let these checks drain after the
last word. The negative control `wave-fec-pulses clip` sends a 10 ps
pulse and must stop with `incorrect launch width` and a nonzero exit.

## Connect a registered receiver

```sh
python3 -B surfing/fec/pulses/register.py --out build/fec/pulses
python3 -B surfing/fec/pulses/register.py --out build/fec/pulses --check
```

Use the generated `register.sv` as the sole definition of
`fec8x30_wave`, `fec_chien_wave`, their pulse models and the original
`*_pipe` companions. The [wrapper](register.py) takes `clk` and
`data`, captures at edge k and updates `result` at edge k+2.
Set the corresponding wave latencies to 2. The period must be 720 ps.
Every known input launches, even a repeated value or an ignored slot.
An unknown input suppresses its pulse and returns an unknown word two
edges later. The wrapper counts `launches` and `captures` and checks
all active captures. The surrounding valid pipeline decides which
results to use.

| Map | Bits in → out | Cells | Launch phase | Pulse at receiver |
| --- | ---: | ---: | ---: | ---: |
| Eight-symbol syndrome | 80 → 300 | 7,031 | 297 ps | 1,305–1,575 ps |
| [Chien evaluation](../eval/generate.py) | 310 → 240 | 6,753 | 409 ps | 1,305–1,575 ps |

To wrap another registered affine map with matching pin names, import
`model` from `pulses.adapter` and `wrapper` from `pulses.register`
with `surfing/fec` on the Python path. Call
`sv, report = model(top, source_text, (input_bits, output_bits))`.
The module name must end in `_wave`. Append
`wrapper(top, (input_bits, output_bits), report["depth"])` for the
clocked model. It rejects depths whose launch phase cannot fit between
edges with 20 ps of guard on both sides.

The event models assume ideal assist routing and equal gate delays.
The delay operators and counters are simulation constructs. These
models cannot establish transistor-level minimum periods, receiver
timing, achieved link rate or power. The optional
[deferred-launch estimate](../../../../wave-eda/surfing/defer/README.md)
scores transmitter groups separately. The 720 ps trial saves 13
estimated sites on the 30-root map and none on the shorter kernels.
All pulse tests use the original graph.

## Apply a projected timing profile

The [syndrome and Chien generator](projected.py) and
[encoder tail generator](projected_tx.py) use
[estimated timing profiles](../../../../wave-eda/surfing/transfer/fec/)
from a different registered circuit. The plan selects a 950 ps period,
380 ps high time and two-edge capture on the syndrome training prefix.
The other two maps use that same period. These are projections from
the Folded cell model with estimated wiring. The model does not
qualify the input aperture or the physical implementation of these
maps with weaker cells.

```sh
python3 -B surfing/fec/pulses/test_profiles.py
python3 -B surfing/fec/pulses/projected.py --dump-graphs
python3 -B surfing/fec/pulses/projected_tx.py --dump-graph
../wave-lab/scripts/cae.sh wave-fec-rx-projected
../wave-lab/scripts/cae.sh wave-fec-roundtrip-projected
```

These commands write `projected.sv` and `projected_tx.sv` in
`build/fec/pulses/` with the timing reports and input graphs.
The projected RX model replaces `register.sv`. The projected TX
model supplies only `fec_tx_tail_registered`. Use the encoder's
ordinary maps for the head and registered reference. For reproducing
the profile selection and its limits, see the
[period screen](../../../../wave-eda/surfing/transfer/fec/plan.py).
Each generator compares graph and profile digests before emitting RTL.

The [event renderer](../../../../wave-rv32/surfing/cones/model.py)
intersects the preceding rail pulse with a local assist. Independent
rise and fall delays reproduce the projected pulse window at the next
level. Each gate computes its own two rails. A receiver holds the
decoded value through capture. Times in the table are relative to
the launching root edge. Setup and hold include the capture-clock
offsets and the ±5% timing screen.

| Map | TX pulse (ps) | Final pulse (ps) | Median receiver update (ps) | Projected setup / hold (ps) |
| --- | ---: | ---: | ---: | ---: |
| Eight-symbol syndrome | 427–700 | 1,369–1,703 | 1,599 | 221.825 / 172.459 |
| Chien evaluation | 510–787 | 1,250–1,572 | 1,479 | 332.586 / 69.098 |
| Encoder tail | 461–732 | 1,282–1,604 | 1,517 | 318.285 / 139.620 |

`python3 -B surfing/fec/pulses/projected.py --period-ps 720`
must fail before writing files. The syndrome projection misses the
two-edge setup requirement by 238.175 ps and the reset requirement
by 35.509 ps under the same stress. A passing ideal 720 ps simulation
does not remove either failure.

## Replay a transmitter and receiver measured in ngspice

[trained.py](trained.py) reads one frozen
[training fit](../../../../wave-eda/surfing/transfer/fec/estimated4/)
and checks its graph identity, timing, training inputs and disjoint
holdout inputs. It emits `trained.sv` and `trained.json`, using
only the training profile to set delays. The profile preserves
median data edges and projects the assist windows to integer delays.
The eight holdout inputs and expected results come from the
[physical fixture](../../../../wave-physical/surfing/fec/fec4_wave/).
No holdout waveform enters profile generation.

```sh
python3 -B surfing/fec/pulses/trained.py --case fec4_wave --out build/fec/trained
python3 -B surfing/fec/pulses/observed.py estimated4
python3 -B surfing/fec/pulses/replay.py
../wave-lab/scripts/cae.sh wave-fec-trained fec4_wave
```

[replay.py](replay.py) regenerates the model and compares its hashes to
the [CAE records](../bench/evidence.json). It reconstructs the printed
transmitter midpoint times from the bench's first input change, clock
phase and per-level profile, and checks capture order and results with
the independent field arithmetic.

For the four-symbol graph the initial 720 ps trial missed prelaunch
timing by 10.766 ps at a −144 ps data phase. The selected estimated-wire
TT trial moves the phase to −235 ps. Relative to the root edge, the
median transmitter pulse spans 520–796 ps and the last level spans
871–1,237 ps. The receiver updates at 1,111 ps for capture at 1,440 ps.
All eight holdout words pass the event test. The transistor traces
show **no useful overlap** on this short graph. The second clock edge
includes time spent in the receiver.

[observed.py](observed.py) compares the selected training samples to
the model. For each level it intersects the windows when every active
rail exceeds 90% of the supply and every inactive rail is below 10%.
It checks individual pulse polarity, order and spacers, including the
three drain launches. The all-pair windows across eight useful launches
span 75–140 ps depending on the level. A uniform 112 ps probe grid
misses their common intersection by 28 ps. The median first-level
probe precedes the all-pair window by 25.5 ps. Consequently an event
check at a pulse midpoint cannot certify full swing at every pin.
Add `--raw` to repeat extraction when the local transistor trace is present.

[product.py](product.py) uses the same receiver interface on nonlinear
field products and compares both settled rails with the original RTL
by Yosys SAT. The default requires a passing fit and rejects mismatched
periods or capture latencies. The explicit `nominal=True` cubing trial
uses 112 ps spacing, launch at 420 ps and a three-edge 720 ps schedule
to exercise the corrector independently of the measured profile.
