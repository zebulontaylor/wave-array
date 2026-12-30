# Signed INT8 systolic array

[`int8_array`](int8_array.sv) computes a 2×K by K×2 matrix product. Each
valid edge supplies one column of the left matrix and one row of the
right matrix. The four processing elements (PEs) multiply signed bytes
and accumulate sign-extended products modulo 2²⁴ or 2³². The
[24-bit design](../../../wave-lab/reports/int8/fast24/README.md) uses
two-bit digits and supports two interleaved lanes.

| Port | Meaning at a rising edge of `clk` |
| --- | --- |
| `rst` | Synchronous reset. Discard all in-flight matrices. |
| `in_valid` | Accept an outer product. A bubble advances the pipeline without changing its matrix sum. |
| `a[15:0]` | Left matrix column, row 0 in the low byte. |
| `b[15:0]` | Right matrix row, column 0 in the low byte. |
| `in_first`, `in_last` | Mark the first and last accepted terms. Both high means K = 1. |
| `out_valid` | The four sums are available together after this edge. |
| `sums` | For width W, signed result (r,c) occupies `sums[W*(2*r+c) +: W]`. The bus contains 96 bits for W = 24 or 128 bits for W = 32. |

Assert reset for at least one edge before use. Start each matrix with
`in_first` and end it with `in_last`. The next matrix can start immediately.
There is no backpressure. Consume the four results whenever `out_valid` is
high. Ignore the data on other cycles, including during reset.

For example, send these two consecutive terms to compute a 2×2 product.

| Edge | `a` | `b` | `in_first` | `in_last` |
| --- | --- | --- | --- | --- |
| n | `16'h0301` | `16'h0605` | 1 | 0 |
| n+1 | `16'h04fe` | `16'h0807` | 0 | 1 |

Both edges have `in_valid=1`. At n+6 with the default latency, the low
word is 1×5 + (−2)×7 = −9. The remaining words from low to high are −10,
43 and 50.

## Accumulator timing

Compile [`int8_fast.sv`](int8_fast.sv) before `int8_array.sv` in the
same compilation unit to select 24-bit sums with `INT8_FAST`. With
signed INT8 inputs, the largest positive product is 16,384.
511 copies fit in a signed 24-bit sum. The 512th wraps to −8,388,608.

For 32-bit sums, use [`int8_sliced.sv`](int8_sliced.sv) instead to
define `INT8_SLICED`, or omit both files for full-width addition.
All versions accept one term per clock and allow a
new matrix on the edge after `in_last`, including consecutive K = 1
matrices.

| Accumulator | Last input to aligned output, `MUL_CYCLES=2` | Example above |
| --- | ---: | --- |
| Full 32-bit addition | 5 edges | n+6 |
| Eight 4-bit additions with registered carries | 12 edges | n+13 |
| Twelve 2-bit additions with registered carries and input masking | 17 edges | n+18 |

[`int8_pair`](int8_pair.sv) instantiates two independent arrays.
Define `INT8_ACC24` for the 24-bit wrapper and supply each lane's
own inputs, clock and control pulses. Offset lane 1 by half a
period to alternate launches between the streams. Keep all terms
of a given matrix in one lane.

In the four-bit version, digit 0 adds the low four bits on the first
accumulation edge. Digit 1 adds bits 7 through 4 and the saved carry
one edge later while digit 0 takes the next term. The remaining
digits repeat this pattern. Each digit stores its running sum. The
upper digits receive the sign extension of the product. A bubble
injects zero into this pipeline, so earlier carries still advance.
The first marker clears the prior value of each digit as it arrives.
Delaying the lower digits aligns them with digit 7 without putting
a 32-bit adder in the feedback path.

## Pipeline and pulse timing

Row 1 and column 1 start one clock behind row 0 and column 0. Operands
move one PE east and south per clock. A term accepted at n reaches PE
(r,c) at n+r+c. The same registers forward the bytes and launch the
[multiplier](int8_mul.sv). The PE captures its 16-bit product two edges
later and starts accumulation on the following edge. Delay registers
align the first three sums with PE (1,1). Continuous traffic sustains
four MACs per clock.

The default RTL models that transaction timing with a product delay.
`MUL_CYCLES=1` omits the delay and reduces each latency by one edge. Both
[physical implementations](../../../wave-physical/int8/build.py) use
`MUL_CYCLES=2` and `INT8_MAPPED` with a generated `int8_region`.

* The registered baseline cuts the multiplier with 23 midpoint flip-flops per PE.
* With `INT8_SURF`, static gates drive 23 internal and 16 output
  single-rail pulse relays per PE. The product register samples the
  output pulses. The four extra ports `fast0`, `eval0`, `fast1` and
  `eval1` each have one bit per PE in row-major order. Provide one
  pulse pair per bank and clock, including reset and bubble cycles.
  The pulse offsets are specific to the routed design.

Run `make int8-check` from `wave-lab` for the RTL proofs and saved PPA
checks. Use `./scripts/cae.sh wave-int8-fast` for the
[24-bit bench](../../tb/int8_fast_tb.sv). The [32-bit bench](../../tb/int8_tb.sv)
uses `./scripts/cae.sh wave-int8-sliced` for four-bit digits or
`./scripts/cae.sh wave-int8` for full-width addition.
Append `-mapped` to use the generated multiplier model.
See the [sliced comparison](../../../wave-lab/reports/int8/sliced/README.md)
and the [full-width comparison](../../../wave-lab/reports/int8/README.md)
for the schedules, gate simulation and power estimates.
