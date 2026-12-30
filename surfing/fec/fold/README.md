# Pipeline the 30-root syndrome recurrence

Use `fec_fold2` or `fec_fold4` after the [eight-symbol kernel](../syndrome/generate.py).
Both accept one 300-bit `partial` every cycle that `in_valid` is high.
After 68 accepted chunks they produce all 30 syndromes of one
[544-symbol codeword](../reference/rs544.py). The next frame can start
on the very next edge. Choose `fec_fold2` for the smaller mapped
implementation at the 1,505.88 ps lane target.

The [generator](generate.py) also emits `fec_stream2` and `fec_stream4`
with the original `fec_stream` parameters and 80-bit data port. The
first symbol occupies bits 9 through 0. The lowest ten result bits
hold root 0. Only `out_valid` qualifies `result`. A synchronous `rst`
discards all incomplete groups and pending results, even if the input
is valid on that edge.

## Schedule one frame

Let edge `k` accept the last partial for a bare fold, or the last
80-bit input for a stream. The table gives the edge after which
`out_valid` asserts. It counts clock cycles even if the following
inputs are bubbles. The wave column assumes `WAVE_LATENCY=1`.

| Fold | Last partial | Wave stream | Two-stage stream |
| --- | ---: | ---: | ---: |
| Original | k | k + 2 | k + 3 |
| Two chunks | k + 3 | k + 5 | k + 6 |
| Four chunks | k + 4 | k + 6 | k + 7 |

For root `j`, write `C = α^(8j)` in the [reference field](../reference/rs544.py).
One original update multiplies the old accumulator by C and adds
the incoming partial using XOR. Grouping D updates gives

```
next = C^D · old ⊕ C^(D−1) · P[0] ⊕ … ⊕ C · P[D−2] ⊕ P[D−1]
```

Each root has its own 10-bit slice. The generator expands the fixed
products as binary XOR trees and registers terms with up to four
inputs. On the last accepted chunk of a group, `pending` receives
that chunk and the earlier slots already have their own registers.
The last slot starts a reduction of all D partials in parallel with
a pipelined multiplication by C^D. The output register combines both
paths, so a frame needs no additional reduction after the final group.

The group commit times are at least D clocks apart. For D = 2 the
state path runs from `result` through `state_0` back to `result`.
For D = 4 it also includes `state_1` and `state_2`. All intermediate
registers run every cycle. During gaps the multiplier sees the held
accumulator and recomputes its value. The counter advances only on
accepted chunks. A delayed write enable commits each group exactly
once. The first group masks the old product, so neither a new frame
nor reset needs to clear hundreds of data flops.

## Compare mapped paths

The [SKY130 reports](../../../../wave-physical/pareto/fec/fold.json)
include the gather, reduction and feedback logic. The HD map defines
`SKY130_FOLD` to keep one local enable flop per root. Five buffers per
four-chunk slot decoder each drive six enable flops. The generic RTL
has the same registered controls. Times below are TT register paths
in ps, including the screen's 20 ps allowance.

| Fold | Group reduction | Feedback | Control | Final result D | Hold spare | Flops | Area (µm²) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Two | 1,123.1 | 1,295.2 | 1,269.1 | 1,003.7 | 300 | 2,213 | 71,979 |
| Four | 1,172.5 | 1,179.3 | 1,088.9 | 705.0 | 300 | 4,555 | 147,707 |

Both folds fit 1,505.88 ps at TT. The same netlists need 5,730 and
5,323 ps respectively at the slow corner. The standalone screen uses
ideal clocks and excludes external input timing and routing. The
[combined map](../../../../wave-physical/pareto/fec/combined.json)
places the two-chunk fold after the original two-stage kernel. Its
feedback takes 1,341.9 ps and control takes 1,340.5 ps. The longest
path is the kernel's input-to-midpoint register path at 1,694.6 ps,
above the lane target.

Using the [balanced input kernel](../syndrome/balanced.py)
with this same fold reduces the [complete TT path](../../../../wave-physical/pareto/fec/balanced.json)
to **1,342 ps**. This map has 5,265 flops and 188,353 µm² of cell
area. It keeps the six-cycle latency from the last input. The fold
uses ordinary registered logic in both the wave and pipeline comparisons.

## Generate and check

From `wave-array`, run the following commands. They leave
`fec_stripe2.sv`, `fec_stripe4.sv`, the original kernel and stream,
and `fold.hex` in `build/fec/fold`.

```sh
python3 -B surfing/fec/fold/run.py --generate
python3 -B surfing/fec/fold/generate.py --check
python3 -B surfing/fec/fold/prove.py
python3 -B surfing/fec/fold/evidence.py
```

[prove.py](prove.py) reads the Yosys netlist and compares all 300
binary equations against repeated reference updates, both with and
without the old accumulator. It checks each term's register depth
and proves the control transition by SAT from arbitrary state.
It runs on both the generic RTL and functional models of the explicit
HD registers and buffers.

The [VCS bench](fec_fold_tb.sv) drives the original and grouped
streams with both kernels. [run.py](run.py) checks every validity
mask and every asserted output against full polynomial evaluation.
The [recorded test](results.json) includes 4,076 accepted chunks,
1,860 bubbles and 17 reset edges. Resets cancel results at different
points in each pipeline, so the six valid-frame counts differ.
To compare a fresh [CAE run](../../../../wave-lab/README.md), replace
`run.ID` below with the retrieved directory.

```sh
../wave-lab/scripts/cae.sh wave-fec-fold
python3 -B surfing/fec/fold/evidence.py --run build/vcs/run.ID
```
