# Ready/valid boundary for a fixed-rate kernel

[`wave_boundary`](wave_boundary.sv) accepts work on `in_valid && in_ready` and delivers results in order on `out_valid && out_ready`. Both transfers use the rising edge of `clk`. Keep the offered operands and `in_valid` steady until acceptance. The kernel samples the operands every clock. `launch` marks which samples count, including when the previous result is still in flight. Never use it to gate the kernel clock.

Assert synchronous `rst` for at least one edge before use. Reset suppresses transfers and discards all pending and buffered work. Old data can still reach the kernel output, but its validity has been cleared. Ignore `out_data` while `out_valid` is low.

## Connect the kernel

Set `WIDTH` to the result width and `K` to the positive number of cycles from operand launch to the kernel's registered output. The defaults are 40 bits and two cycles. The table assumes a launch at edge `n` with no older work or stalls.

| Edge | With `K=2` | Event |
| --- | --- | --- |
| `n` | 0 | The kernel samples the operands and the boundary reserves a FIFO slot. |
| `n+K` | 2 | The kernel updates its output register. |
| `n+K+1` | 3 | The FIFO samples `result`. The word becomes valid after this edge. |
| `n+K+2` | 4 | The consumer can transfer the word. |

Use [`elastic_tile`](elastic_tile.sv) for a [2×2 tile](../rtl/dot4_tile.sv) with ready/valid ports. Drive `rows` and `cols` as in the [streaming tile](../README.md#streaming-tile) and read `sums` on output transfers. The wrapper selects the capture latency from `PIPELINED`. The boundary shifts `launch` to schedule FIFO writes, so it needs no separate tile validity signal.

| `PIPELINED` | Capture latency `K` | First transfer | Slots | FIFO bits | Control bits | Tile bits |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `1` (default) | 2 | `n+4` | 5 | 200 | 18 | 232 |
| `0` (zero-delay RTL) | 1 | `n+3` | 4 | 160 | 14 | 104 |

[Flattened synthesis](storage.ys) shares input registers across rows and columns. Tile storage includes 64 input bits, 40 sum bits and, for the registered kernel, 128 product bits. The RTL tracks two pointers, two counters and `K+1` pending bits. The control counts also include a copy of the FIFO read address that Yosys retains before technology mapping (two bits for `K=1`, three for `K=2`).

The wrapper uses the registered kernel for two-cycle capture. Before connecting a physical wave kernel with `K=2`, verify the capture edge with timing analysis and a timed test. Keep the kernel's capture register ahead of the FIFO. If that register uses a shifted capture clock, check setup and hold from capture to the FIFO write edge. If an extra register is needed to realign the result, include that cycle in `K` and delay any associated tags by the same amount.

## What happens during a stall

The `K+3` slots cover both in-flight and queued work. A return converts a reservation into a queued result even if the consumer has stopped. The oldest word stays stable until transfer or reset. When all slots are reserved, the boundary blocks launches until the cycle after a transfer. This avoids a combinational path from `out_ready` to `in_ready`. The extra slot allows one launch every clock when the consumer stays ready.

[Sutherland's micropipelines](https://arc.cecs.pdx.edu/wp-content/uploads/2023/04/Sutherland_Micropipelines_TuringAward_ACM_1989.pdf) use request and acknowledgement events to control storage between stages. Here a shared clock fixes the return schedule. Only the endpoints handshake. No stage inside the timed logic can stop a wave.

## Check the protocol

From `wave-array/`, run

```sh
yosys -s elastic/check.ys
yosys -s elastic/storage.ys
../wave-lab/scripts/cae.sh wave-array-elastic
```

Expect two `SUCCESS!` lines, for `K=2` and `K=1`. Each SAT proof covers 16 steps with reset asserted at step one. Later resets, input validity, two-bit tokens and downstream readiness are unconstrained. The [reference queue](boundary_check.sv) stores tokens at acceptance and counts down to their earliest transfer. Comparing readiness, launch, validity and every valid output checks saturation, order, missing or repeated words, stall stability and flushing within the bound.

The boundary also checks that the read and write pointers stay in range, every return has space, and the reservation count equals queued plus pending work. After `K+3` consecutive edges with `out_ready` high and no launches, all reservations must be clear. The proofs assume a fixed-latency kernel and do not check arithmetic, physical timing or eventual progress under indefinite stalls.

In the final `stat` report for each configuration, `$_DFFE_PP_` counts FIFO bits, `$_DFF_P_` counts tile bits and both synchronous-reset cell types count control bits.

The [CAE testbench](elastic_tile_tb.sv) computes the four expected sums at acceptance and compares all 40 bits on every valid cycle, including stalls. It exercises 64 consecutive launches, two launches followed by a 32-cycle stall, a full queue with a waiting offer, reset with queued and pending work, and 1,024 cycles of deterministic traffic. At full capacity the first dequeue leaves `in_ready` low on that edge and restores it on the next. After the final drain, delivered and reset-discarded counts must add up to the accepted count. Look for `PASS elastic_tile_tb` in `build/vcs/run.*/summary.log`.
