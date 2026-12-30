# Consecutive input patterns in the surfing tile

[`transition.burst(name)`](transition.py) returns 324 packed input words
for `dot4` or `tile`. The same sequence exercises every pair of consecutive
operand values at every data cell in the [regular](README.md) and
[alternative](OPTIMIZED.md) graphs. This includes repeats. There is no
transition from the last word back to the first.

A two-input cell has four operand values and 16 ordered pairs. A three-input
cell has eight values and 64 pairs. For example, `7 → 3` means `a` and `b`
stay high while `c` goes low. Input `a` occupies bit zero of the operand code.
A history-sensitive circuit can respond differently to `7 → 3` and
`0 → 3` even though both end with the same operands.

## Reproduce the counts

Run from `wave-array` with Python 3.10+ and the sibling `wave-eda` checkout.
These checks compute Boolean values without compiling a simulator.

```sh
python3 -B surfing/transition.py
python3 -B -m unittest discover -s surfing -p test_transition.py
```

The table counts distinct combinations of physical cell ID, previous
operands and current operands. The [directed sequence](patterns.py) uses
20 dot or 29 tile launches. The [native replay stream](../../wave-eda/surfing/native/__init__.py)
uses 10,240 launches. Each stream starts with no previous word.

| Design | Directed | Native | 324 launches | All pairs |
| --- | ---: | ---: | ---: | ---: |
| Regular dot | 3,814 | 7,163 | 7,256 | 7,256 |
| Staggered dot | 3,718 | 7,125 | 7,228 | 7,228 |
| Fanout dot | 3,470 | 6,869 | 6,972 | 6,972 |
| Fused dot | 2,865 | 8,094 | 8,420 | 8,420 |
| Regular tile | 18,083 | 29,186 | 29,536 | 29,536 |
| Staggered tile | 17,558 | 28,780 | 29,168 | 29,168 |
| Fanout tile | 16,329 | 27,494 | 27,888 | 27,888 |
| Fused tile | 14,348 | 32,596 | 33,680 | 33,680 |

The generated `build/surfing/transition.json` includes `words` and `witnesses`
under each design. For example, `tile.cases.fused.native.missing` maps cell
IDs to untested `[previous, current]` pairs. For a custom stream,
`transition.summarize(g, words, details=True)` returns those counts and
gaps for graph `g`. The checker follows each transmitter's `input_bits`
mapping so that all its copies carry the same Boolean value.

## Two-word stress cases

The [three-input parity cell](../../wave-physical/surfing/fused/parity.spice)
uses internal nodes shared by multiple paths. To exercise potential charge
sharing, start with the pairs below. Each row counts `sxor3` cells that see
the indicated change on that launch. In the middle row `a` can change or
stay the same. These counts measure stimulus coverage. An electrical failure
requires separate transistor-level evidence.

| Operand change | Dot launch 1 | Dot launch 2 | Cells per dot | Cells per tile |
| --- | --- | --- | ---: | ---: |
| `7 → 3` | `0x3fffdfff` | `0xb6df36fb` | 18 of 54 | 72 of 216 |
| `c` changes and `b` holds | `0xff7fbd6c` | `0x3a34142d` | 41 of 54 | 164 of 216 |
| `7 → 2` | `0xffffffff` | `0xe6d6a6fa` | 25 of 54 | 100 of 216 |

Use `transition.witnesses("tile")["7_to_3"]` to obtain the corresponding
64-bit words. These pairs came from a search over input bit flips. The
search gives examples with many simultaneous changes, with no guarantee
of a maximum. Across the full fused tile, the directed stream reaches
`7 → 3` at 52 of 216 cells. The native stream reaches 188. The 324-word
stream reaches all 216.

The generator starts with the six stress words. It groups identical
operand patterns across designs and picks a successor that covers the
most remaining groups. When the current word has no untested successor,
it chooses a new predecessor with many untested pairs. Both rows receive
the same row vector and both columns receive the same column vector.
Use mixed tile launches as well to expose crossed outputs. Coverage here
describes settled operand values at each individual cell. Longer histories,
joint patterns across cells, skew and recovery require separate checks.
See the [connected full-adder sweep](../../wave-physical/surfing/fused/run.py)
for a transistor-level history test.
