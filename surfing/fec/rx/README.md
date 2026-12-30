# Decode a stream of RS(544,514) words

[`fec_rx`](fec_rx.sv) accepts eight consecutive 10-bit symbols per transfer.
A word occupies 68 transfers, including all 30 parity symbols. Lane `i`
occupies bits `10*i +: 10`. Symbol 0 is the coefficient of `z^543`.
The [field reference](../reference/README.md) defines the encoding.
The [banked link](../README.md) uses 16 copies of this receiver.

## Handshake and status

Assert synchronous active-high `rst` for an edge before use. Reset discards
partial words, work in flight and queued output. The first subsequent
input transfer starts a new word.

* Transfer `data[79:0]` on a rising edge with `in_valid && in_ready`.
  Keep `data` and `in_valid` stable while blocked. Input gaps pause
  assembly. Each word reserves a slot on its first transfer, so the
  remaining 67 beats always have room.
* Transfer `result[79:0]` on `out_valid && out_ready`. All output fields
  hold while blocked. `last` marks the 68th beat. The receiver returns
  the full word in input order with the same status on every beat.
* With `failed=0`, `corrected[3:0]` counts repaired symbols, including
  parity. With `failed=1`, the receiver returns the received word unchanged
  and sets `corrected=0`. Discard that word or handle the error upstream.

Up to 15 symbol errors per word are correctable. Beyond 15, a received
word can be within 15 changes of a different codeword. The
[bench](run.py) constructs that case by copying 16 nonzero symbols from
a weight-31 codeword into an all-zero word. The receiver makes 15 changes
and reports success on the other codeword.

## Schedule and storage

The first [syndrome stream](../syndrome/README.md) evaluates the input at
all 30 roots. The [key solver](../key/fec_key.sv) computes scaled locator
and evaluator coefficients. [Chien search and Forney evaluation](../eval/README.md)
produce a candidate correction mask in transmission order. A second
syndrome stream checks the mask. The input and mask must have identical
syndromes because their XOR must be a codeword. The receiver also rejects
invalid keys, degrees above 15, a mismatch between degree and root count,
and roots with a zero numerator or denominator. No output beat is eligible
until these checks finish.

For an uninterrupted word starting at rising edge 0 with `out_ready=1`,
the table gives the edge **after which** each signal is visible.
A downstream register samples it one edge later.

| Output | Default RTL | Registered or two-edge pulse model |
| --- | ---: | ---: |
| Input syndromes | 69 | 70 |
| Key | 130 | 131 |
| Correction mask | 149–216 | 151–218 |
| Mask syndromes | 219 | 222 |
| Word eligible for readout | 220 | 223 |
| Decoder output | 221–288 | 224–291 |

A new word can start every 68 clocks, regardless of the error count.
`PIPELINED=1` selects conventional midpoint registers in both syndrome
maps and the Chien map. Default RTL uses `PIPELINED=0` with
`SYNDROME_LATENCY=EVAL_LATENCY=1`. Set both latencies to 2 only with
[matching two-edge kernels](../pulses/README.md). They control valid
alignment and do not delay the data path.

Two 340×80 arrays hold received beats and correction masks for five
words. Five more arrays hold 308 bits per slot for the syndrome, degree
and flags. Each slot is reusable on the last output transfer, even if the
next word starts on that edge. At capacity, `in_ready` falls before a
new word starts. Stalls never stop a launched computation.

## Check the receiver

From `wave-array` with Python 3.10+ and Yosys, run the offline checks.

```sh
python3 -B -m unittest -v surfing.fec.rx.test_rx
yosys -Q -s surfing/fec/rx/queue.ys
python3 -B surfing/fec/rx/resources.py --check
```

The tests compare the fixture with the [software decoder](../decoder/README.md),
rebuild the expected [CAE trace hashes](../bench/evidence.json) and alter
log rows to check rejection. The [induction proof](queue.ys)
covers slot accounting, beat bounds and readiness through arbitrary
stalls. It assumes a reset at startup and one outstanding complete input
word for each verification event. Arithmetic, memory contents and progress
of the solver are outside the proof.

Use [the CAE launcher](../../../../wave-lab/README.md#run-vcs-on-cae)
for the RTL and event simulations. Run these commands sequentially
because each prepares its own `build/fec/rx/rx.hex` and `config.sv`.

```sh
../wave-lab/scripts/cae.sh wave-fec-rx
../wave-lab/scripts/cae.sh wave-fec-rx-pulses
../wave-lab/scripts/cae.sh wave-fec-rx-projected
```

| Trial | Words per decoder | Checks |
| --- | ---: | --- |
| RTL | 84 | 69 consecutive words covering all symbol positions, then 15 under stalls |
| Digital pulse model | 47 | 32 consecutive words, then 15 under stalls, with 720 ps between launches |
| Projected pulse model | 10 | Consecutive words at a modeled 950 ps period with a 380 ps high interval |

The [bench](fec_rx_tb.sv) checks the candidate and registered decoder
before every transfer, including stalled cycles. It independently forces
an incorrect correction mask, root count and evaluator failure on clean
words. Expect `PASS fec_rx_tb frames=...` and zero transfer and validation
exit codes in `build/vcs/run.*/summary.log`. For a mismatch, inspect the
cycle in `rx.log`. Each response packs `in_ready`, qualified `out_valid`,
`failed`, `corrected`, `last` and `result` from high to low, with the
payload and status masked when invalid. Both event trials use RTL timing
for the surrounding solver, feedback, storage and control. Their clock
periods do not establish a physical operating frequency for the decoder.

## Feed the receiver from the pulse encoder

The [round-trip bench](fec_roundtrip_tb.sv) connects the pulse tail to
the encoder's feedback loop. The receiver samples the encoder's output
through an XOR error mask. Both syndrome passes and Chien evaluation
use the same clock as the transmitter. Run either trial from `wave-array`.

```sh
../wave-lab/scripts/cae.sh wave-fec-roundtrip
../wave-lab/scripts/cae.sh wave-fec-roundtrip-projected
```

The first trial uses 720 ps digital pulse timing. The second uses the
950 ps projected profiles. Both send eight words over 544 consecutive
beats. The [fixture](roundtrip.py) tags each message in the first two
symbols, poisons every parity slot and checks the transmitted word before
applying channel errors. Cases include 15 changes across the message and
parity boundary, 15 parity errors and a 16-error degree overflow.

On tag 6, one channel error is correctable. The bench forces a wrong
`S0` bit at the last pulse capture of the mask check. The receiver must
return that tagged word unchanged with `failed=1` and decode tag 7
normally. Expect `PASS fec_roundtrip_tb frames=8` and successful validation.
In `roundtrip.log`, `T` records the transmitted and received chunks, `F`
marks the injected fault, and `R` records failure, count, framing and result.

## Compare storage and logic

[`resources.py`](resources.py) regenerates the RTL maps in memory and
uses hierarchical Yosys synthesis with generic bit cells. It stops before
memory expansion and skips ABC. Use `--check` to verify the [saved
reports](resources/) against the RTL, synthesis commands, cell subtotals
and array sizes. Omit it to rerun synthesis and write logs and JSON to
`build/fec/rx/resources/`.

```sh
for top in fec_rx fec_link fec_link_striped; do
    python3 -B surfing/fec/rx/resources.py --top "$top" --check
done
```

In the [receiver report](resources/fec_rx.json), `wave2` counts the
two-edge validity pipeline with the combinational maps. `wave` uses
default RTL and `pipe` has midpoint registers. These counts omit clock
distribution, pulse generation, dual-rail implementation and memory
periphery. They cannot predict mapped area or power.
