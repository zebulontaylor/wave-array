# Shorter surfing reductions

[The alternative graphs](optimized.py) compute the same four unsigned
10-bit dot products as the [regular tile](README.md). They change when
products enter the reduction, which circuits distribute the inputs, or
how the full adders compute parity.

| Tile | Data cells | `sbuf` | Levels | Most cells on one level | Rail pairs per transmitter |
| --- | ---: | ---: | ---: | ---: | ---: |
| Regular | 1,936 | 984 | 16 | 256 | 1 |
| `staggered` | 1,844 | 892 | 16 | 236 | 1 |
| `fanout` | 1,524 | 572 | 14 | 256 | 4 |
| `fused` | 1,028 | 292 | 11 | 256 | 4 |

The counts include every buffer in the physical graph. They exclude the
64 transmitters, 40 receivers and pulse distribution. Each tile uses four
timing spines with 64 data slots per tap. Saving 20 slots at the peak
still leaves `staggered` above the capacity of three spines. The other two
variants remove complete levels and need a larger transmitter. Compare
area using the physical cell sizes and timing circuits.

## Place the half adders

Every dot starts with 64 partial products and ends with ten bits. A full
adder replaces three bits by two, so each dot needs 54 full adders. A
half adder replaces two bits by two. It moves a carry to the next weight
without decreasing the total population.

Each column starts with its products and the carries from the preceding
column. For an even population, one half adder and the remaining full
adders leave a single sum bit. For an odd population, only full adders
are needed. The schedule specifies how many full adders go before the
half adder. Each adder takes the earliest available operands. For example,
the 24 bits at weight 3 use 11 full adders and one half adder. In
`staggered`, the half adder goes after the tenth full adder. In `fused`,
it goes last. This changes when the next column receives its carries.

Earlier full adders usually save buffers. Their sum takes two steps in
the regular design, so the reduction in live wires takes effect two
levels after the operands arrive. The schedule search compared the total
number of occupied slots across all levels, counting late input copies,
operand alignment and final padding. These are feasible schedules with
no claim of global optimality.

## Connect the transmitters and gates

* **Staggered.** `PRODUCT_LEVELS[i][j]` places the product of row bit
  `i` and column bit `j` on a level from 1 to 5. Off-diagonal dots use
  the transpose. Each input bit therefore supplies one row and one
  column of this table. A free port feeds a product or another buffer.
  All 384 copy buffers remain. The schedule removes 92 alignment buffers.
  A shared copy can feed two dots, so distribute the timing loads in
  level order. The standalone dot keeps a regular input tree and uses
  the revised half-adder positions.
* **Fanout.** A [shared transmitter](../../wave-physical/surfing/io/fanout.spice)
  drives four true/false output pairs on the tile, or two on a single
  dot. Each pair feeds two products. In JSON, `inputs` lists the physical
  pairs. For pair `i`, `input_bits[i]` names its packed word bit.
  Tile pairs 0–3 share bit 0 and one launch pulse. Each pair has its own
  output inverters. This removes 384 copy buffers from the tile. The
  adder schedule removes another 28 buffers.
* **Fused.** The same transmitters feed a reduction with 216
  [three-input parity gates](../../wave-physical/surfing/fused/parity.spice).
  Each computes its sum alongside `smaj` in one step. This saves one
  `sxor` and the third-input buffer at each full adder. Three fewer
  levels and a different half-adder schedule save 64 more buffers. The
  remaining 24 `sxor` cells belong to the half adders.
  The original three-input circuit has a
  [history-dependent pulse failure](../../wave-physical/surfing/optimized/README.md)
  that corrupts the stored result.

## Reproduce the checks

Run from `wave-array` with Python 3.10+. The first two commands verify
the [saved input hashes and counts](optimized.json) offline. The third
requires Yosys and writes JSON and settled SystemVerilog in
`build/surfing/optimized/VARIANT/`.

```sh
python3 -B surfing/optimized_results.py
python3 -B -m unittest discover -s surfing -p test_optimized.py
python3 -B surfing/optimized.py
```

For each graph, the generator checks fanout, adjacent levels and the
physical-to-logical pin mapping. The [integer proof](prove.py) compares
64 weighted products for a dot and 256 for the tile against the registered
RTL. It represents transmitter aliases by identity trees and inserts
identity stages around the two-XOR expansion of each three-input parity
gate. These extra stages exist only in the proof. The settled model ties
aliases to the same word bit and uses two XORs per three-input parity.
Yosys checks the model's cells and wiring.

To repeat the settled regressions, use the
[CAE launcher](../../wave-lab/README.md#run-vcs-on-cae).

```sh
../wave-lab/scripts/cae.sh wave-surfing-optimized staggered
../wave-lab/scripts/cae.sh wave-surfing-optimized fanout
../wave-lab/scripts/cae.sh wave-surfing-optimized fused
```

Each `build/vcs/run.*/summary.log` should contain
`PASS surfing_tb (10000 launches)`. To refresh the saved hashes, pass
the three returned run directories in the order above to
`python3 -B surfing/optimized_results.py --capture`.
For pulse overlap, recovery and the stored outputs, use the
[connected transistor measurements](../../wave-physical/surfing/optimized/README.md).
