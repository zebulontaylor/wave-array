# Error bursts on an aligned 800GBASE-R link

[lanes.py](lanes.py) maps four RS(544,514) words to 32 PCS lanes or eight
bit-multiplexed lanes. It converts errors on those streams into the
`error_mask[1279:0]` consumed by [fec_link](../gearbox/fec_link.sv).
On one lane of the paired mapping, **any burst confined to 282 consecutive
PAM4 decisions fits the 15-symbol correction radius of each word**.
Starting at decision 18 on lane 0, inverting both bits for 283 decisions
damages 16, 16, 15 and 15 symbols. The [decoder](../decoder/README.md)
flags the first two words.

The model assumes aligned, zero-skew streams with known lane identities
and hard decisions after demapping. It keeps lock through an outage.
It excludes slips, alignment acquisition, analog signaling and any error
propagation before this interface.

## Lane and bit order

The four words are 0A, 0B, 1A, 1B, in that order. For flow `f`, stripe
`k = 0…67` and pair `j = 0…7`, send symbol `8*k+j` on PCS lanes
`16*f+2*j` and `16*f+2*j+1`. Use A then B for even `k`, B then A for
odd `k`. Send the least significant bit of each 10-bit symbol first.
See the [IEEE task force's distribution algorithm](https://grouper.ieee.org/groups/802/3/bs/public/16_05/ofelt_3bs_03_0516.pdf#page=18)
and the [802.3df ballot response pointing to Figure 119–11](https://www.ieee802.org/3/df/comments/D3p2/8023df_D3p2_comments_final_clause.pdf#page=7).
[markers.py](markers.py) encodes the [Annex 172A inputs](../reference/README.md#check-against-ieee-codewords),
checks all four published codewords and compares the first 120 bits of
each reconstructed lane with the [IEEE Clause 172 alignment markers](https://ieee802.org/3/publication/df/Clause_172_AlignmentMarkerTables.txt).

For the 32:8 PMA model, take one bit from each of two PCS lanes in flow 0,
then one from each of two in flow 1. The
[IEEE ballot response on bit order](https://www.ieee802.org/3/df/comments/D3p0/8023df_D3p0_comments_final_clause.pdf#page=32)
specifies the flow grouping. The following wiring choices let us measure
its sensitivity to the PCS lane pairing.

- `PAIRED` uses `(2j, 2j+1, 16+2j, 17+2j)` on output `j`.
  The four bit positions carry 0A, 0B, 1A, 1B, then 0B, 0A, 1B, 1A
  on the next stripe. See [IEEE P802.3df, option A](https://www.ieee802.org/3/df/public/22_12/ran_3df_01_2212.pdf#page=4).
- `SAME_PARITY` uses `(i, i+2, i+16, i+18)` for
  `i = 0, 1, 4, 5, 8, 9, 12, 13`. Each stripe draws two symbols from
  the same word per flow, then alternates words in the next stripe.

Each group spans 680 bits on every PCS lane or 2,720 bits per multiplexed
lane. On row `r = 0…16`, symbol `32*r+i` of word `c` occupies
`data[320*c+10*i +: 10]` and the corresponding mask bits. For example,
run this from `wave-array` to create the 283-decision failure.

```sh
PYTHONPATH=surfing/fec python3 -B - <<'PY'
from channel.lanes import burst, deserialize
from gearbox.vectors import pack

errors = deserialize([burst(2*18, 2*283)] + [0]*7)
masks = [pack(errors, row) for row in range(17)]
assert sum(row.bit_count() for row in masks) == 566
assert [sum(bool(x) for x in word) for word in errors] == [16, 16, 15, 15]
PY
```

## Where correction runs out

[sweep.py](sweep.py) extends an inversion at every starting position until
one word contains 16 damaged symbols. It counts the next group separately
when a burst crosses the boundary. A subset of these flips can damage only
the same or fewer symbols. There are 21,760 bit starts per mapping. For
whole PAM4 decisions, the 10,880 even starts each allow both bits per
decision to flip.

| Mapping | Safe at every bit start | First longer burst, starts over limit | Safe at every PAM4 start |
| --- | ---: | ---: | ---: |
| One PCS lane | 291 bits | 1,216 at 292 bits | — |
| Paired | 563 bits | 848 at 564 bits | 282 decisions |
| Same parity | 525 bits | 864 at 526 bits | 262 decisions |

At [53.125 GBd](https://www.ieee802.org/3/df/public/22_07/healey_3df_01a_2207.pdf#page=11)
the two decision limits span 5.31 and 4.93 ns. They apply to an isolated
fault on one lane. Inverting 280 bits starting at bit 6 on **both** paired
lanes 0 and 1 damages 16 symbols in every word.

[results.json](results.json) records 512 seeded placements for each fixed
bit count. Each draw selects distinct bits across all eight lanes of one
group. Histogram bin `n` counts groups with `n` words outside the radius.
Only 4 of 512 draws of 60 flips stayed inside the radius. A contiguous
60-bit inversion on paired lane 4 starting at bit 480 touches only two
symbols per word. These counts describe the injected patterns. They
cannot predict field BER or guarantee detection beyond 15 bad symbols.

## Reproduce the checks

From `wave-array`, run these commands with Python 3.10 or newer.

```sh
python3 -B surfing/fec/channel/markers.py --fetch
python3 -B -m unittest discover -s surfing/fec/channel -v
python3 -B surfing/fec/channel/sweep.py
../wave-lab/scripts/cae.sh wave-fec-channel
```

The first command caches three hash-checked IEEE tables in
`build/fec/reference/`. The IEEE test skips without them. The sweep and
CAE fixture work without the cache. The [lab launcher](../../../../wave-lab/README.md)
uses the same local `build/fec/link/link.hex` as the other link tests.
Run these jobs sequentially.

[run.py](run.py) scores 408 consecutive beats across 24 synthetic groups
against the software decoder. [Cases](cases.py) include aligned and
offset inversions, two adjacent groups sharing an 800-bit burst, dispersed
errors and dropouts that force received bits low. Of 96 words, 14 were
clean, 64 needed correction and 18 exceeded the radius and were flagged
by the receiver. The bench records TX, the masked RX input, all output
symbols and the per-word status. The checker compares every row against
the model. The sweep also verifies the stimulus and trace digests and
`PASS fec_link_tb frames=24` in the [CAE records](../bench/evidence.json).
