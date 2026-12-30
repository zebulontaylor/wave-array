# Relay bounds for the fused 2×2 tile

The [fused schedule](../OPTIMIZED.md) uses the fewest data cells in this
family with a common output level. Its 292 relays are also the minimum
with the original 24 half adders. Minimizing relays alone replaces 20
relays with 40 more half adders, which adds 60 cells overall.

| Schedule | Product gates | Full adders | Half adders | Relays | Data cells | Levels |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Existing fused | 256 | 216 | 24 | 292 | 1,028 | 11 |
| Fewest relays, then fewest half adders | 256 | 216 | 64 | 272 | 1,088 | 11 |

Each full adder uses `sxor3` and `smaj` in parallel. Each half adder uses
`sxor` and `sand`. The area conclusion applies to the data cells when a
half adder costs at least one relay and each cell type has a fixed area.
It excludes wiring, transmitters, timing spines, receivers and any gains
from different circuits or encodings.

## Arithmetic and fanout assumptions

Each dot has 64 distinct product gates, ten unsigned output bits and
no dropped carries. Each wire advances one level through a relay or
enters one adder with other bits of the same weight. Both adder outputs
appear at the next level. The four reductions are independent.

Each input bit has [four transmitter pairs](../../../wave-physical/surfing/io/fanout.spice)
and [each pair drives exactly two pins](../optimized.py). The resulting
eight paths per bit serve exactly eight product inputs. Each path must
reach a product and relays cannot merge paths. Branching again would
produce too many leaves. Delaying a product therefore takes two operand
relays per level, while computing it at level 1 and delaying its result
takes only one. This argument does not cover unused transmitter pins,
smaller transmitter banks or gates that combine multiplication and addition.

## How the search proves the bounds

The [integer search](frontier.py) works on one dot at a time. Its product
counts, from low to high weight, are `4, 8, 12, 16, 12, 8, 4, 0, 0, 0`.
Only full adders reduce the number of live bits, so there must be 54.
If every wire is counted at its column weight, the total starts at 900
and ends at 1,023. Each half adder at weight `j` increases it by `2**j`.
The difference of 123 has six set bits, so at least six half adders are
necessary. The same budget caps the carries leaving each column.

Let `T` be the sum of the ten receiver levels, `S` the sum of the 54
full-adder input levels, and `H` the number of half adders. Count the
occupied data cells one level at a time. Each final output contributes
its receiver level to the total. Each full adder removes one wire after
its input level. This gives `T + S` cells and therefore

```text
relays = T + S − 64 − 2 × 54 − 2 × H
```

For each column the search keeps the arrival counts of carries from
the preceding column. It enumerates the full and half adders at each
level. If three idle bits remain, the next same-weight adder can use
those bits now. Advancing it preserves the integer sum and can only
decrease its cost. With two idle bits the search also considers waiting
for a third bit. Among plans sending the same number of carries, a
cheaper or equally costly plan that sends at least as many by every
level can replace the later one. Its carries can always wait.

The minimum of `S − H` is 141. The fused schedule reaches it with the
fewest possible half adders, so no larger half-adder count can improve
data area at the stated relative cost. To minimize relays alone, the
search minimizes `124 × (S − 2 × H) + H`. At most 123 half adders are
possible, so the last term only breaks ties. The minimum `S − 2 × H`
is 130 at 16 half adders per dot.

## Earlier receivers

Bit 0 needs two arithmetic levels after the four products. At each
subsequent weight through bit 8, at least two bits must combine, including
the final carry from the preceding weight. Bit 9 can use the last carry
directly. The earliest possible output levels are therefore
`3, 4, 5, 6, 7, 8, 9, 10, 11, 11`. Both schedules attain them before
terminal padding.

| Allowed receiver levels | Minimum tile relays with 24 half adders | Minimum tile relays with 64 half adders |
| --- | ---: | ---: |
| 11 only | 292 | 272 |
| 10–11 | 260 | 240 |
| 9–11 | 232 | 212 |
| 8–11 | 208 | 188 |
| 3–11 | 148 | 128 |

These counts follow by removing only terminal relays and adjusting
`T`. Using earlier receivers requires separate pulse and read timing
checks. The bounds do not establish a safe read time.

## Reproduce the result

From `wave-array`, use Python 3.10+ and Yosys on your path.

```sh
python3 -B surfing/schedule/test_frontier.py
python3 -B surfing/schedule/frontier.py
```

The tests compare small columns with exhaustive searches that allow idle
steps. The second command builds the fewest-relay graph in memory and
checks both common-level graphs with the [existing arithmetic proof](../prove.py).
It checks fanout, timing spine capacity, 256 weighted terms against
the registered RTL and the settled dual-rail wiring. Expect 1,028 and
1,088 cells followed by the receiver-level bounds.
