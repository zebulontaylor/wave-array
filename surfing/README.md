# Dual-rail surfing arithmetic

[The generator](graph.py) builds a pulse network for the same unsigned matrix
product as [`dot4_tile`](../rtl/dot4_tile.sv). It takes two rows and two
columns, each containing four 4-bit operands. Every launch sends one pulse
per input bit, including bits that stay at zero. The 40 outputs carry four
10-bit dot products. Each sum can reach 900.

## Graph interface

From `wave-array`, run `python3 -B surfing/graph.py` with Python 3.10+ to
write `build/surfing/NAME.json` and `build/surfing/NAME.sv` for each design.
The JSON is the connection list for a pulse circuit. The SystemVerilog
evaluates both rails for a settled word and omits all timing and state.

| Name | Input fields, low bits first | Output fields, low bits first | Levels | Dual-rail cells |
| --- | --- | --- | ---: | ---: |
| `fa` | Three individual bits | Sum, carry | 2 | 5 |
| `add2` | Two 2-bit words | 3-bit sum | 3 | 11 |
| `mul2` | Two 2-bit words | 4-bit product | 3 | 12 |
| `dot4` | 16-bit `a`, 16-bit `b` | 10-bit sum | 15 | 452 |
| `tile` | 32-bit `rows`, 32-bit `cols` | 40-bit `sums` | 16 | 1,936 |

With `surfing/` on the Python path, `graph.build(name)` returns the same
dictionary as the JSON. `graph.reference(name, word)` takes a packed unsigned
integer and returns the packed result. For `tile`, lane `k` starts at bit
`16*r + 4*k` of `word` for row `r` and bit `32 + 16*c + 4*k` for column `c`.
The dot product starts at output bit `10*(2*r+c)`.

Each graph has `name`, `inputs`, `nodes`, `depth` and `outputs`. A wire ID
denotes a true/false rail pair. A pulse on the true rail represents one.
A pulse on the false rail represents zero. Both rails return low between
pulses. `inputs` lists the level-zero drivers in bit order, starting at ID
zero. Every following ID names the output of one cell in `nodes`, ordered
by increasing level. For example, the first node of `fa` is

```json
{"id":3,"op":"sxor","args":[0,1],"level":1}
```

Connect the pairs in `args` to the corresponding
[cell](../../wave-physical/surfing/cells/dual.spice) in order, true rail
first. Supply the traveling timing pulse for that level on `fast`. Each
edge goes from level `d` to `d+1`. The wire drives one or two loads, counting
the final receivers. `outputs` lists IDs at level `depth` in bit order.

[`levels.levels(graph)`](levels.py) returns a list of wire IDs for each
level, starting with the inputs. Pass `by_output=True` to group the tile
cells by destination dot product within each level. Each quarter of that
list can then use a separate timing spine. The shared input bank stays
in packed order. Neither option changes the data connections.

## Reduction and buffering

Each tile operand bit feeds eight partial products through a binary tree
of six `sbuf` cells. The 256 `sand` products enter columns by weight.
Within each column, the earliest pair goes to a half adder when the count
is even. Then each full adder consumes the three earliest available bits.
A sum stays in its column and a carry goes to the next column.

A half adder uses `sxor` and `sand` in parallel. A full adder computes
`sxor(a,b)` and `smaj(a,b,c)` while an `sbuf` forwards `c`. At the next level
a second `sxor` completes the sum. The carry can feed another adder one
level before this sum is ready. The 216 full adders and 24 half adders
use 456 XORs, 216 majorities and 24 more ANDs. Of the 984 buffers, 384
distribute inputs, 216 forward the third operand and 384 align other
operands and outputs. These totals exclude transmitters, receivers and the
timing network.

The [alternative schedules](OPTIMIZED.md) reduce the tile to 1,844 cells
using the same gates, or 1,524 with shared transmitters. The
[connected tests](../../wave-physical/surfing/optimized/README.md) also
examine a three-input parity circuit that can pulse on the wrong rail.

Equal level counts do not imply equal arrival times. For example, two
agreeing inputs can fire a majority gate before the third input arrives.
There are no sampling steps between cells. The
[transistor deck generator](../../wave-physical/surfing/tile/run.py)
connects the data cells and timing network to test pulse propagation.
The 16 levels specify circuit depth, independent of the launch period or
receiver latency.

## Exercise the rails

Run `python3 -B surfing/patterns.py` to print packed inputs and expected
outputs in hex. [`patterns.directed(name)`](patterns.py) returns the input
words. Its 20 launches for `dot4` and 29 for `tile` cover all 1,596 and
6,640 combinations of cell ID and operand values, respectively. For example,
each majority cell sees all eight triples. The generator favors large
operands in half of its 2,048 candidate words to exercise high carries.
It greedily covers the remaining patterns after the five fixed launches
in `patterns.analog(name)`.

For `tile`, the five launches give these results in packed order.

| Launch | Row 0, col 0 | Row 0, col 1 | Row 1, col 0 | Row 1, col 1 |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 0 | 0 | 0 | 0 |
| 1 | 900 | 900 | 900 | 900 |
| 2 | 123 | 123 | 123 | 123 |
| 3 | 504 | 540 | 552 | 468 |
| 4 | 519 | 483 | 471 | 555 |

Launches 1 and 2 differ in every output bit, as do launches 3 and 4.
The coverage counts describe settled cell inputs. They do not cover every
transition between words, relative arrival time or pulse width.

## Check the arithmetic

From `wave-array`, run the offline checks and the Yosys proof.

```sh
python3 -B surfing/archive.py
python3 -B -m unittest discover -s surfing
python3 -B surfing/prove.py
```

The [archive check](archive.py) regenerates the graphs and compares counts
and source hashes with [the saved results](results.json). The unit tests
skip one rail-swap check when Yosys is absent. The [proof](prove.py)
requires Yosys. It proves both settled outputs of each cell for every
one-hot input combination and checks every instance against the graph.
It then substitutes `sum + 2*carry = a + b + c` for each full adder and
the two-input identity for each half adder. For `dot4` and `tile` it
independently traces the registered RTL through launch, product and result
registers, checks for truncation and compares the integer coefficient of
every input bit product. Expect 256 matching terms and 1,936 matched cell
instances for the tile.

To repeat the [functional bench](surfing_tb.sv), run the
[CAE launcher](../../wave-lab/README.md#run-vcs-on-cae). It regenerates the
graph and the model before staging the test.

```sh
../wave-lab/scripts/cae.sh wave-surfing
```

Expect `PASS surfing_tb (10000 launches)` in the returned
`build/vcs/run.*/summary.log`. The bench checks that each output pair is
one-hot and delays its result for comparison with the registered tile.
The delay belongs to the bench. VCS checks Boolean behavior only.
To replace the saved evidence, run `python3 -B surfing/archive.py --capture RUN`
with the returned run directory. This reruns the proof and checks that
the staged inputs match the generated model.
