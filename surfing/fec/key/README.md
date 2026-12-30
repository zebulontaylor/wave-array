# RS(544,514) key equation

[fec_key.sv](fec_key.sv) accepts a syndrome vector on rising edge n when
`in_valid` is high and the solver is idle. It raises `out_valid` for one
clock just after edge n+60. A downstream register captures the result on
edge n+61, the earliest edge for another request. Later requests can have
arbitrary gaps. The [receiver](../rx/fec_rx.sv) supplies at least 68 clocks
between requests. Pulses during service are ignored. Synchronous active-high
`rst` cancels all work, including a request or completion on that edge.
The output payload matters only while `out_valid` is high.
The [four-context alternative](interleaved/README.md) pipelines the
same recurrence for a higher clock rate and a 240-clock response.

| Port | Order and meaning |
| --- | --- |
| `syndromes[299:0]` | Sⱼ = R(αʲ) for j = 0…29. The first sample is in bits 9:0. |
| `locator[159:0]` | C(z) in ascending order, 16 coefficients. C₀ is nonzero for a usable key. |
| `evaluator[149:0]` | Ω(z) in ascending order, 15 coefficients, with the same scale as C. |
| `degree[4:0]` | Berlekamp–Massey linear complexity L, from 0 through 30. |
| `failed` | L exceeds 15. Discard both polynomials and preserve the response slot. |

For a correctable word, Ω = S C mod z³⁰ has degree below L. Both
polynomials can be scaled by the same nonzero factor because the scale
cancels when dividing by the formal derivative in Forney's formula. A zero
syndrome vector gives C = 1, Ω = 0 and L = 0. See the [field and symbol
conventions](../reference/README.md).

A clear `failed` flag alone cannot establish successful correction.
For example, an isolated nonzero S₀ followed by 29 zero samples gives L = 1
and a constant locator with no root. The receiver checks the root count,
evaluation status and correction syndromes. Beyond 15 errors even a valid
correction may select another codeword. [run.py](run.py) splits a
31-symbol codeword into 16 and 15 nonzero symbols with identical syndromes.

## Recurrence

Each of 30 rounds has two clocks. The first computes the discrepancy
d = Σ Cᵢ Sₙ₋ᵢ with 16 field multipliers, zero-padding negative indices.
A second bank of 31 multipliers computes b times the current pair (C, Ω),
where b is the last discrepancy that increased L, initially 1. On the
second clock that bank computes d times a delayed auxiliary pair. XOR of
the two products becomes the next (C, Ω).

If d is nonzero and 2L ≤ n, set L to n + 1 − L, save b = d and replace
the auxiliary pair by z times the old pair. Otherwise multiply the auxiliary
pair by z. The auxiliary starts at z times (1, S). Tracking Ω alongside C
works because both operations commute with multiplication by S modulo z¹⁵.
Once L exceeds 15, 2L is larger than every remaining index. Truncated
coefficients cannot change the overflow decision.

## Reproduce the checks

From `wave-array`, run

```sh
python3 -B surfing/fec/key/test_key.py -v
yosys -Q -s surfing/fec/key/product.ys
yosys -Q -s surfing/fec/key/schedule.ys
../wave-lab/scripts/cae.sh wave-fec-key
```

[product.ys](product.ys) proves every field product against independent
bit-serial reduction. [schedule.ys](schedule.ys) cuts the discrepancy into
an arbitrary input and proves completion, reset cancellation, degree updates,
overflow and a nonzero discrepancy scale by induction after an initial reset.
The arithmetic comparison of complete keys is vector-based.

The CAE bench logs response edges, status, degree and both polynomials.
The checker compares them after scaling an independent, full-length
algorithm with explicit division and convolution. It also constructs
correctable keys directly from error factors. The Python tests cross-check
the [software decoder](../decoder/), exercise every linear complexity and
reject altered timing, degree, flags, scale and coefficients. Expect 220
responses including 15 overflows, with five further requests canceled.
To compare a saved CAE trace again, regenerate its inputs with
`python3 -B surfing/fec/key/run.py --generate` and pass the retrieved
`build/vcs/run.NAME` directory to `python3 -B surfing/fec/key/run.py --check`.

## TT mapping screen

From `wave-array`, set [SKY130HD](../../../../wave-physical/README.md)
and run `python3 -B surfing/fec/key/timing.py`. Each map and its OpenSTA
path reports appear under `build/fec/key/tt/`. Compare `timing.json` there
with the [saved results](timing.json).

The [front-end screen](../../../../wave-physical/pareto/fec/map.py) and
this check use 48 ps input and clock transitions, 6 fF output loads and
a 20 ps guard. The table reports minimum setup periods from clocked starts
to data (D) and enable (DE) pins. Hold and pulse checks are separate.
The ideal 10 ns reference clock sets the launch and capture edges. The
screen excludes primary-input delays, extracted wiring, clock skew and
other corners.

| TT map | Area (µm²) | D (ps) | DE (ps) | Slew violations | Capacitance violations |
| --- | ---: | ---: | ---: | ---: | ---: |
| Base | 117,961 | 36,559 | 41,588 | 15,990 | 18 |
| ABC sizing | 122,980 | 3,044 | 23,141 | 1,372 | 2 |
| Sizing and enable trees | 124,459 | 3,044 | 3,150 | 0 | 0 |

The first two maps exceed electrical limits, so their path delays are
diagnostic only. The third inserts 197 noninverting buffers on enable nets
with 1,050 and 320 sinks. All maps have 1,394 registers. After buffering,
the worst data path goes from `update` to `locator[133]`. The worst enable
path goes from `round_idx[3]` to `failed`. Minimum guarded hold slack is
486 ps, and the clock pulse bound is 866 ps. The 3,150 ps setup bound
exceeds the 1,505.88 ps target even before routing.
