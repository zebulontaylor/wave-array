# Compute RS(544,514) syndromes

[The generator](generate.py) emits an eight-symbol input stage and one
accumulator per syndrome. An engine accepts 80 coded bits per rising edge
and produces all 30 syndromes every 68 valid beats. The two smaller
kernels isolate one nontrivial syndrome for circuit experiments.

## Symbol order and arithmetic

The first beat carries coefficients `c543` through `c536` in ascending
10-bit fields, starting at `data[9:0]`. The final beat ends with `c0`.
Field bit `i` multiplies `x^i`. The [reference](../reference/rs544.py)
uses the modulus `x^10 + x^3 + 1` and primitive element α = 2.

For a chunk of width *w* with symbols *d₀* through *d_{w−1}*, set
*r* = αʲ. The chunk and accumulator compute

```text
P[j] = d[0] r^(w-1) + ... + d[w-2] r + d[w-1]
S[j] = P[j]                          on the first chunk
S[j] = S[j] r^w + P[j]               on later chunks
```

Each addition is XOR. Each multiplication uses a fixed field coefficient.
The generator reduces each input basis bit modulo the field polynomial
and forms one XOR tree per output bit. After 68 updates, the default
`result[10*j +: 10]` holds the full codeword evaluated at αʲ for *j*
from 0 through 29. For example, a word with only `c0 = 1` produces 30
ones. A word with only `c543 = 1` produces α^(543j) in field *j*.

## Register boundaries

Each chunk module has just `clk`, `data` and `result`. Both versions
sample input on edge *k* and accept another chunk on every clock.
`_wave` captures on *k* + 1 in RTL. `_pipe` registers intermediate
parities near the middle of each tree and captures on *k* + 2.
The counts below describe the generated trees before synthesis or
sharing. The intermediate bits belong only to `_pipe`.

| Module prefix | Symbols | Root exponents | Input → output bits | Binary XORs | Intermediate bits |
| --- | ---: | --- | ---: | ---: | ---: |
| `fec4` | 4 | 17 | 40 → 10 | 118 | 35 |
| `fec8` | 8 | 17 | 80 → 10 | 324 | 47 |
| `fec8x30` | 8 | 0–29 | 80 → 300 | 8,037 | 1,204 |

`fec_stream` adds synchronous `rst`, `in_valid` and `out_valid`. Reset
drops all pending chunks. A gap pauses the chunk count while data already
in flight advances. `fec_fold` consumes each valid partial and updates
its registered result in one clock. The result bus is meaningful as a
completed syndrome only on `out_valid`. Consecutive words need no gap.

| `PIPELINED` | Last accepted input | Full syndrome available after | First input to result, no gaps |
| ---: | --- | --- | --- |
| 0 | *k* | *k* + 2 | 69 clocks |
| 1 | *k* | *k* + 3 | 70 clocks |

For a replacement wave kernel that takes *L* clocks from launch to
capture, set `WAVE_LATENCY=L`. This parameter aligns validity only.
The full syndrome then appears after *k* + *L* + 1. The accumulator's
feedback still has one clock for the constant multiplication, addition
and selection. A shorter kernel period increases throughput only if this
path and the clock and control distribution can also meet the period.

With a clock of *f* GHz, one engine consumes 80*f* Gb/s of coded data.
It processes *f*/68 billion codewords per second at continuous input.
Instantiating separate root ranges partitions logic but preserves the
input rate. Independent engine copies multiply bandwidth when each copy
gets a different codeword. The [bank](../gearbox/fec_bank.sv) handles
that distribution. Excluding parity, the symbol payload fraction is
514/544 before any other line coding.

## Generate and check

Run from `wave-array` with Python 3.10+ and Yosys.

```sh
python3 -B surfing/fec/syndrome/generate.py
python3 -B surfing/fec/syndrome/generate.py --check
python3 -B surfing/fec/syndrome/prove.py
../wave-lab/scripts/cae.sh wave-fec full
```

The first command writes `build/fec/syndrome/{fec4,fec8,fec8x30,fec_stream}.sv`.
[The proof](prove.py) extracts each output's bit support and register
depth from the Yosys design. It compares the full maps with the
reference's symbol-by-symbol evaluation. A separate SAT check proves
one accumulator step from arbitrary state for every reset, valid and
partial value. It includes the count wrap and output-valid condition.
The [CAE test](../bench/run.py) checks the streaming connections and
latency over 12,438 launches per kernel and 25 words per stream.

To produce six syndromes per word at 16 symbols per clock, run

```sh
python3 -B surfing/fec/syndrome/generate.py --symbols 16 --first 12 --roots 6 \
    --out build/fec/roots12
```

This emits `fec16x6.sv` and `fec_stream.sv` for exponents 12 through 17.
Each word takes 34 valid chunks. Use a separate directory for a custom
stream because all configurations share the `fec_fold` and `fec_stream`
module names. Width must divide 544 and the requested roots must lie in
0–29. The proof and CAE commands above target the default configuration.
