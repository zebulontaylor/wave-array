# RS(544,514) link for 800GBASE-R

[The link](gearbox/fec_link.sv) encodes four independent codewords, applies
an XOR error mask to the coded stream and decodes the received symbols.
[The striped receiver](gearbox/fec_striped.sv) processes four chunks of
each word together. Both use the same 1,280-bit bus and transmitter.

The boundary is the FEC sublayer. In the
[IEEE Annex 172A examples](https://ieee802.org/3/publication/df/Annex_172A_Table_172A-3_to_Table_172A-6.txt),
use four words in order 0A, 0B, 1A, 1B. The caller handles alignment, PCS
lane distribution and reordering. The [field and table guide](reference/README.md)
defines symbol order, including the different packing of the IEEE input
and output examples.

## Port and timing contract

Use `fec_link` or `fec_link_striped`. Count rising edges of `clk`.
Synchronous high `rst` cancels partial groups and pending results, clears
`fault` and returns both ends to group 0, row 0. The first post-reset
transfer starts a fresh group. Neither top applies backpressure.

| Port | Contract |
| --- | --- |
| `in_valid`, `data[1279:0]` | Each asserted edge accepts one row. A gap pauses input assembly. Seventeen accepted rows make a group. |
| `tx_valid`, `tx_data[1279:0]`, `tx_last` | The encoded group occupies 17 consecutive rows. `tx_last` marks row 16. |
| `error_mask[1279:0]` | Sampled with each valid TX row by the receiver at the next rising edge. Drive zero to send a clean row. Each set bit flips the corresponding coded bit. |
| `out_valid`, `result[1279:0]`, `last` | The receiver returns the complete group including parity. `last` marks row 16. |
| `corrected[15:0]`, `failed[3:0]` | For word `c`, `corrected[4*c +: 4]` counts repaired symbols. On `failed[c]`, the receiver returns the received word unchanged and reports zero repairs. Status accompanies every valid row. |
| `fault` | A scheduling error, such as a slot overflow or disagreement between word-valid signals, invalidates the stream. Reset before restarting. |

Row `r`, word `c`, symbol `i` occupies bits `320*c + 10*i +: 10` for
`c = 0..3` and `i = 0..31`. This is symbol `32*r + i` of word `c`.
Rows 0–15 hold 512 message symbols per word. Row 16 holds two more
message symbols and 30 parity slots. The encoder ignores the contents
of these slots on input. To recover the message, keep the first 514
symbols of each successful output word. The code corrects up to 15
bad symbols **per word**, including parity. Beyond that bound, some
patterns decode as a different valid word.

For a group starting at edge 0 with no gaps, the RTL presents these
registered outputs just after the indicated edges.

| Top | TX rows | RX rows | First RX input edge to first result |
| --- | ---: | ---: | ---: |
| `fec_link` | 72–88 | 365–381 | 292 clocks |
| `fec_link #(.PIPELINED(1))` | 72–88 | 368–384 | 295 clocks |
| `fec_link_striped` | 72–88 | 196–212 | 123 clocks |

The receiver samples the first TX row at edge 73. For a group with
input gaps, shift both output windows by the delay in accepting its last
row. Each successive group can start 17 clocks later. These edge counts
use settled RTL. The [rate and storage budget](../../../wave-lab/reports/fec/README.md)
distinguishes circuit measurements from the 664.0625 MHz line-rate target.

## Where the words go

* [Ingress](gearbox/fec_bank.sv) writes group `g` into bank `g % 4`.
  The bank feeds four engines eight symbols apiece for 68 ticks. It reads
  row `r` into the unpacking register `1 + 4*r` clocks after the group
  completes. The next write to that address occurs at least `52 + r`
  clocks after completion. At row 16 the two events are three clocks
  apart. No read depends on a same-address write.
* [Egress](gearbox/fec_link.sv) collects 52 chunks before it starts a
  17-row drain. It reads row 16 one clock after receiving chunk 67.
  The next group in that bank can write chunk 0 at the same time.
  The transmitter uses 16 [encoders](encoder/fec_encode_stream.sv).
  The banked receiver uses 16 [decoders](rx/README.md) with the same
  gearboxes. The separate `fec_bank` top returns only the
  [30 syndromes](syndrome/README.md) of each word.
* [Striped RX](gearbox/fec_striped.sv) replaces both receive gearboxes.
  In each word, stripe `s` processes positions `32*r + 8*s` through
  `32*r + 8*s + 7`. For syndrome `j`, each accumulator advances by
  α^(32j). Multiply the final four folds by α^(8(3−s)j) and XOR them.
  Four [key solvers](key/README.md) per word take turns every 17 clocks.
  The [Chien and Forney lanes](eval/README.md) start at the same four
  offsets and advance by 32 positions per tick. A second set of syndrome
  accumulators checks the correction masks before any output leaves.

## Run the checks

From `wave-array` with Python 3.10+ and [CAE access](../../../wave-lab/README.md#run-vcs-on-cae),
run the following commands.

```sh
../wave-lab/scripts/cae.sh wave-fec-bank
../wave-lab/scripts/cae.sh wave-fec-link
../wave-lab/scripts/cae.sh wave-fec-striped
```

The bank test checks both register depths and interrupts assembly at
each row boundary. Expect 128 completed words per design. The two
[link tests](gearbox/fec_link_tb.sv) share [stimulus](gearbox/vectors.py)
and score the transmitted, corrupted and returned rows on their exact
edges. Each finishes 38 four-word groups after reset. Look for
`frames=38` and successful log transfer and validation in each
`build/vcs/run.*/summary.log`. The trace in `link.log` records TX
outputs as `T`, channel samples as `C` and decoded rows as `R`.

For local elaboration, run `python3 -B surfing/fec/gearbox/striped.py --generate`.
This writes the shared RTL maps, the stripe transforms in
`build/fec/striped/fec_stripe_maps.sv` and `build/fec/link/link.hex`.
The [reference checks](reference/README.md) run separately.
