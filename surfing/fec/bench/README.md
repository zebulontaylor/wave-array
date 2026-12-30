# Verify the FEC link and its kernels

Start in `wave-lab` with the sibling repositories present. The
[link contract](../README.md) defines the codeword, bus order and decoder
status. The [CAE launcher](../../../../wave-lab/README.md#run-vcs-on-cae)
uses one SSH master per job and copies the logs back to
`wave-array/build/vcs/run.*/`.

```sh
make fec-check          # Offline reference, replay and Yosys checks
make fec-proof          # Additional algebra and scheduling proofs
make fec-view           # Write build/fec.html for local viewing
make fec-vcs-smoke      # First CAE check, no external vector download
make fec-vcs-all        # Full registered, streaming and timed suites
```

The two full suites can also run separately with `make fec-vcs` and
`make fec-vcs-pulses`. Each calls `make fec-annex` to fetch missing
[IEEE example tables](../reference/README.md) and verify their digests.
The offline tests skip the table-specific checks if the cache is empty.
`make fec-transfer` uses NumPy and PyTorch to check the saved transfer
profiles on the CPU.

## Choose a single CAE test

Pass the command suffix below to `./scripts/cae.sh` from `wave-lab`.
For example, `./scripts/cae.sh wave-fec full` regenerates the input
stream, checks both RTL implementations and compares their answers with
an independent polynomial calculation. Run `make fec-annex` before
the first standalone encoder test.

| Command suffix | What the bench checks |
| --- | --- |
| `wave-fec smoke`, `wave-fec full` | Three syndrome maps and two streaming accumulators. Smoke uses 1,091 launches per map and nine codewords per accumulator. Full uses 12,438 and 25. |
| `wave-fec-bank`, `wave-fec-fold` | Four parallel words at 32 symbols each, plus the separate two-way and four-way accumulation trials. |
| `wave-fec-key`, `wave-fec-key4` | Key equations, overflow and cancellation. The four-context version also checks request tags. |
| `wave-fec-eval`, `wave-fec-products` | Chien search and Forney correction, then the intermediate products of two consecutive words with 15 symbol errors each. |
| `wave-fec-tx`, `wave-fec-tx-group4`, `wave-fec-rx` | Independent encoder and decoder tests including stalls. |
| `wave-fec-rx-key4` | Seven-slot receivers using the four-context key solver, including backpressure and resets. |
| `wave-fec-link`, `wave-fec-striped` | Same 152 codewords on the banked and striped receivers, with 544 consecutive transfers at full bus width. |
| `wave-fec-channel` | Lane-mapped error bursts over 96 codewords. |
| `wave-fec-pulses full` | Replay the full syndrome vectors at both 420 and 720 ps launch intervals. |
| `wave-fec-tx-pulses`, `wave-fec-rx-pulses` | Exercise the pulse models in the encoder and decoder at 720 ps. |
| `wave-fec-rx-projected` | Exercise ten consecutive words with the 950 ps projected delays. |
| `wave-fec-products-rx` | Check the denominator cube in the live correction path and reject a deliberately corrupted product. |
| `wave-fec-link-projected` | At 950 ps in the model, verify 48 words over 204 consecutive rows and 152 simultaneous overlaps across 16 syndrome engines. |
| `wave-fec-roundtrip`, `wave-fec-roundtrip-projected` | Connect an encoder, error channel and decoder in one timed simulation. |

The ordinary `*_wave` RTL checks edge counts. In the
[pulse models](../pulses/README.md), each logic level sends two rails.
At the sampling point exactly one rail must be high. Both must return
low before the next word. The dense syndrome trial checks three distinct
words at levels 0, 4 and 8 at one instant. The projected runs use fitted
delays. Neither kind of simulation establishes a physical line rate.

## Read or reproduce the evidence

[The archive](evidence.json) records VCS markers, input hashes and
trace hashes by command. From `wave-array`, run
`python3 -B surfing/fec/bench/evidence.py` to check the source files and
regenerate the kernel, bank and link traces without a simulator. Add
`--logs` on a machine that has the recorded CAE directories to verify
the raw traces, source snapshots and exit codes too. To record a new
run, pass `--record 'wave-fec full' build/vcs/run.XXXXXXXX` with its
actual directory name.

* `fec.hex` starts with a count, followed by reset, valid and 80-bit
  input data per clock. The first symbol occupies bits 9–0.
* `kernels.hex` contains that data and the expected four-symbol root 17,
  eight-symbol root 17 and all 30 eight-symbol results in hexadecimal.
  Root zero occupies the low ten bits of the 300-bit answer.
* In `fec.log`, `K` rows give the zero-based launch index and the three
  actual results. Every clock launches, including stream gaps. The
  one-cycle result is held for comparison with the two-cycle result.
  `W` and `P` give the output edge and syndrome after 68 accepted chunks.
  They arrive two and three edges after the last accepted chunk.
  Reset cancels incomplete words and pending outputs.
* In `bank.log`, `B` rows give the edge, four-bit active-bank mask and
  1,280-bit routed bus. The checker reconstructs the routes from external
  input rows. It also verifies every returned syndrome and valid edge.

For a deliberate failure, run `./scripts/cae.sh wave-fec-pulses clip`
from `wave-lab`. The first pulse is 10 ps wide instead of 270 ps.
The simulator must report `incorrect launch width` and the launcher
must return 3. This negative test stays separate from the passing suites.
