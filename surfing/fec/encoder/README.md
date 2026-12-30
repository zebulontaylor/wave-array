# Streaming RS(544,514) encoder

[`fec_encode_stream`](fec_encode_stream.sv) accepts eight 10-bit symbols on
each rising edge with `in_valid`. Symbol 0 occupies `data[9:0]`. Send 68
beats per codeword in [polynomial order](../reference/README.md).
The first valid beat after synchronous `rst` starts a new word. Reset
discards pending output. A bubble leaves the word position unchanged.

| Beat | Input | Output in the same symbol slots |
| --- | --- | --- |
| 0–63 | 512 payload symbols | Unchanged payload |
| 64 | Final two payload symbols in bits 19:0 | Those two symbols followed by p₂₉ through p₂₄ |
| 65–67 | Ignored | p₂₃ through p₀ |

Even the ignored beats require `in_valid`. A new codeword can start on
the clock after beat 67. For a launch at edge `k`, read the registered
`result` after the edge in the table when `out_valid` is set.

| Module | First result | Last result for one continuous word | Next word starts |
| --- | --- | --- | --- |
| `fec_encode_stream` | k + 1 | k + 68 | k + 68 |
| `fec_encode_group4` | k + 4 | k + 71 | k + 68 |

For backpressure, `fec_encode_elastic` puts the first module behind a
[four-slot boundary](../../../elastic/README.md). Hold `in_valid` and
`data` until `in_ready`. The first output transfer can occur at edge
`k + 3`, the last at `k + 70` without stalls. Accepting a beat reserves
its output slot before launch. A stalled receiver can stop new transfers
while the arithmetic keeps its clock.

## Where the traveling pulse fits

Prepend six zero symbols internally so the 514 payload symbols fill 65
eight-symbol groups. Let `M(f)` be the 30-symbol remainder of
`f(z) z^30` modulo the generator. Split it into `M0..M3` in transmission
order with sizes 8, 8, 8 and 6. Pad the last tap with two trailing zeros.
If `f[i]` is the input group XOR the current remainder head, shifting
the remainder by eight symbols gives

```text
head[i] = M0(f[i-1]) XOR M1(f[i-2]) XOR M2(f[i-3]) XOR M3(f[i-4])
```

The first group starts with a zero head. Three zero feedbacks after
group 64 shift out the remaining parity. Consequently the early 160
bits stay in the clocked feedback path. The late 140 bits first affect
the third subsequent accepted beat. `fec_tx_history` stores early
returns and forwards a just-in-time result when all three beats arrive
without gaps.

The [generator](generate.py) emits a registered `fec_tx_tail_pipe`
with a midpoint register and `fec_tx_tail_wave` with launch and capture
registers. Set `PIPELINED=1` for the two-clock reference. Zero-delay wave
RTL uses `PIPELINED=0, WAVE_LATENCY=1`. Use latency 2 only with a
two-clock implementation. The parameter changes tag timing alone.

The [pulse bench](fec_tx_tb.sv) connects the dual-rail graph to the
same feedback input as the registered map. Eight ideal 112 ps stages,
a 409 ps launch offset and a 270 ps pulse center the output on the second
720 ps clock edge. The monitors check each level for complementary rails
and a return to zero. This is an event model. The remaining logic uses
zero-delay RTL, so 720 ps does not bound the encoder clock period.

## Four-beat lookahead

The [grouped generator](group4/generate.py) prepends 30 zeros instead.
This makes 17 complete groups of 32 symbols ending on beats 0, 4, …, 64.
XOR the previous 30-symbol remainder into the first 30 symbols of each
group, then apply the fixed 320-to-300-bit remainder map. The first
group of the next word arrives four clocks after the last update.

The map shares all 31 nonempty XORs of each five-bit slice. Two levels
of four-input reductions feed a final reduction and feedback XOR.
`PIPELINED=0` removes the register between the two reductions. The
held input stays unchanged until the next update. Both variants reserve
four clocks for the calculation. A dedicated engine has one useful map
launch per four beats. Sharing the map across codewords would also need
staggered inputs, per-word state and output alignment. The area below
charges each engine for its own map.

## Check the encoder

From `wave-array` with Python 3.10+, Yosys and SymbiYosys, run

```sh
python3 -B surfing/fec/encoder/generate.py
python3 -B surfing/fec/encoder/group4/generate.py
python3 -B surfing/fec/encoder/prove.py
python3 -B surfing/fec/encoder/group4/prove.py
sby -ft surfing/fec/encoder/history.sby
python3 -B surfing/fec/encoder/timing.py --check
```

The RTL appears under `build/fec/encoder/`. [The algebra check](prove.py)
reads the Yosys XOR maps and counts registers on each path. It propagates
all 5,140 independent payload bits through the four-tap equation and
checks every syndrome by shift and XOR. Omitting the late map changes
all 300 parity functions. [The grouped check](group4/prove.py) compares
both lookahead maps with those columns. The separate [PDR proof](history_check.sv)
checks that the history returns the third previous accepted bit after
reset for arbitrary bubbles and both capture latencies.

Run the [CAE regressions](../../../../wave-lab/README.md#run-vcs-on-cae)
after caching the IEEE tables.

```sh
python3 -B surfing/fec/reference/annex.py --fetch
../wave-lab/scripts/cae.sh wave-fec-tx
../wave-lab/scripts/cae.sh wave-fec-tx-pulses
../wave-lab/scripts/cae.sh wave-fec-tx-group4
```

Each test checks 156 codewords including four Annex 172A examples,
10,064 consecutive accepted beats and eight codewords with gaps. The
[fixture](run.py) inverts the supplied parity slots and interrupts words
on reset. The elastic check also covers a full queue and downstream stalls.
Look for `frames=156` in `build/vcs/run.*/summary.log`. The pulse run
checks 11,793 launches including bubbles. The [trace digests](../bench/evidence.json)
identify the exact inputs and outputs.

## Feedback timing

[The SKY130 HD screen](timing.json) uses a 1,505.882 ps clock, the
664.0625 MHz target for an 80-bit engine. Each engine would carry
53.125 Gb/s coded and 50.1953125 Gb/s of RS payload at that frequency.
Sixteen such engines would move 850 Gb/s coded. Those figures assume
one valid beat on every clock, including parity slots. The design misses
the slow corner.

[The script](timing.py) maps each complete stream at TT with Yosys
0.59+110 and ABC. It exposes enable muxes so ABC can buffer their loads.
The first profile uses a 1,506 ps ABC goal. The second uses 1,000 ps
and replaces `clkbuf_1` and `buf_2` with `buf_4`, `o21ai_1` with
`o21ai_2` and `or2_2` with `or2_4` throughout each netlist. Both
profiles use the same OpenSTA 2.7.0 clock period at all three corners.

The table gives mapped area per dedicated stream and worst register
setup slack in ps. Positive slack meets that ideal-clock check. All
rows use ordinary single-rail cells timed at one clock per register
interval, including the variants without a midpoint. They exclude dual-rail launchers, pulse
distribution, the optional FIFO, clock trees and wiring.

| Update | Midpoint | ABC goal (ps) | DFFs | Area (µm²) | TT | FF | SS |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 symbols | Yes | 1506 | 1,899 | 113,631 | −1304 | −207 | −11135 |
| 8 symbols | No | 1506 | 1,178 | 100,999 | −1281 | −222 | −11118 |
| 32 symbols | Yes | 1506 | 9,208 | 375,983 | −267 | +359 | −5520 |
| 32 symbols | No | 1506 | 4,464 | 282,641 | −281 | +351 | −6310 |
| 8 symbols | Yes | 1000 | 1,899 | 115,054 | −1293 | −196 | −11140 |
| 8 symbols | No | 1000 | 1,178 | 102,476 | −1201 | −123 | −10889 |
| 32 symbols | Yes | 1000 | 9,208 | 379,883 | +22 | +591 | −4756 |
| 32 symbols | No | 1000 | 4,464 | 289,911 | −217 | +449 | −6473 |

Only the stronger registered 32-symbol design meets TT. Its four
feedback stages have +263, +229, +690 and +451 ps of setup slack in
order from the feedback register around the loop. The tightest path
runs from `beat[1]` to a feedback register. The gain costs 3.30 times the
dedicated area of the stronger eight-symbol pipeline and three more
cycles of latency. Removing the grouped midpoint leaves its combined
reduction stage 71 ps short at TT.

All eight maps have positive register hold slack and no reported slew,
capacitance or fanout violations in these checks. The screen assumes
ideal clocks with 100 ps transition and omits uncertainty, interconnect
and external I/O timing. A 22 ps setup margin leaves very little room
for those costs. See [timing.json](timing.json) for the stage slacks,
library and netlist hashes.

To rebuild from `wave-array`, set
[`SKY130HD`](../../../../wave-lab/README.md#rebuild-the-arithmetic-experiment)
to the directory containing the three Liberty files. Run

```sh
python3 -B surfing/fec/encoder/timing.py
python3 -B surfing/fec/encoder/timing.py --stronger
python3 -B surfing/fec/encoder/timing.py --check --reports
```

Each profile writes mapping logs, netlists and per-corner reports under
`build/fec/encoder/sta/`. The last command compares local results to the
archive. A different tool build can change the mapping and its hash.
