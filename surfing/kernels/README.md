# Combinational arithmetic benchmarks

Each SystemVerilog file defines one unsigned combinational top. The
[manifest](manifest.json) lists the port widths in declaration order.
Within each input or output word, the first port occupies the low bits.
For example, `dot4` takes `a` in bits 0–15 and `b` in bits 16–31.

| Top | Operation | Largest result |
| --- | --- | ---: |
| [`dot4`](dot4.sv) | Sum four products of corresponding 4-bit lanes in `a` and `b` | 900 |
| [`mul8`](mul8.sv) | Multiply two 8-bit operands | 65,025 |
| [`add16`](add16.sv) | Add two 16-bit operands, including the carry in bit 16 | 131,070 |
| [`popcount16`](popcount16.sv) | Count the set bits in `data` | 16 |
| [`sum8`](sum8.sv) | Sum the eight 4-bit lanes in `data` | 120 |

Lane `i` starts at bit `4*i`. For the default parameters,
[`reference.evaluate`](reference.py) takes a top name and a dictionary of
unsigned input values and returns a dictionary keyed by output port.
For example, `evaluate("dot4", {"a": 0x4321, "b": 0x1111})` returns
`{"sum": 10}`.

From `wave-array` with Python 3.10+ and Yosys, run

```sh
python3 -B -m unittest discover -s surfing/kernels
```

The tests check the port declarations against the manifest and compare the
RTL with the Python results for zero, full scale and each individual input bit.
They also prove a renamed instance of `mul8` with `WIDTH=5` for every operand
pair. The [dot product proof](dot4_equiv.ys) compares the combinational result
with [`dot4_wave` and `dot4_pipe`](../../rtl/dot4.sv) at edges `k+1` and `k+2`
for an arbitrary launch at edge `k`.
