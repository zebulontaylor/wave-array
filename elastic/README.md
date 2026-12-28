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

Here is the connection for the [registered tile](../rtl/dot4_tile.sv) in a module with the same clock and reset.

```systemverilog
logic launch, tile_valid;
logic [39:0] sums;

dot4_tile #(.PIPELINED(1'b1)) tile (
    .clk, .rst, .in_valid(launch), .rows, .cols,
    .out_valid(tile_valid), .sums
);

wave_boundary #(.WIDTH(40), .K(2)) boundary (
    .clk, .rst, .in_valid, .in_ready, .launch, .result(sums),
    .out_valid, .out_ready, .out_data
);
```

The boundary tracks validity internally. In this example, `tile_valid` marks the same FIFO write as `pending[K]` outside reset. For `PIPELINED=0` in zero-delay RTL, use `K=1`. Only use `K=2` with a physical wave kernel if timing establishes two-cycle capture. Set the tile's `VALID_LATENCY` to match. Changing either parameter alone leaves the data path unchanged.

Keep the kernel's capture register ahead of the FIFO. If that register uses a shifted capture clock, check setup and hold from capture to the FIFO write edge. If an extra register is needed to realign the result, include that cycle in `K` and delay any associated tags by the same amount.

## What happens during a stall

The `K+3` slots cover both in-flight and queued work. A return converts a reservation into a queued result even if the consumer has stopped. The oldest word stays stable until transfer or reset. When all slots are reserved, the boundary blocks launches until the cycle after a transfer. This avoids a combinational path from `out_ready` to `in_ready`. The extra slot allows one launch every clock when the consumer stays ready.

[Sutherland's micropipelines](https://arc.cecs.pdx.edu/wp-content/uploads/2023/04/Sutherland_Micropipelines_TuringAward_ACM_1989.pdf) use request and acknowledgement events to control storage between stages. Here a shared clock fixes the return schedule. Only the endpoints handshake. No stage inside the timed logic can stop a wave.

## Check the protocol

From `wave-array/`, run

```sh
yosys -s elastic/check.ys
```

Expect two `SUCCESS!` lines, for `K=2` and `K=1`. Each SAT proof covers 16 steps with reset asserted at step one. Later resets, input validity, two-bit tokens and downstream readiness are unconstrained. The [reference queue](boundary_check.sv) stores tokens at acceptance and counts down to their earliest transfer. Comparing readiness, launch, validity and every valid output checks saturation, order, missing or repeated words, stall stability and flushing within the bound. The proofs assume a fixed-latency kernel and do not check arithmetic, physical timing or eventual progress under indefinite stalls.
