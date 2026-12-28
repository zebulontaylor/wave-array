# Wave array

[The dot product kernels](rtl/dot4.sv) compute four unsigned 4-bit products and add them in pairs. Both variants accept a new pair of vectors on every rising edge of `clk`. Lane `i` occupies bits `4*i +: 4` of each 16-bit input `a` and `b`. The 10-bit output `sum` holds the full result, up to 900.

| Top | Registers | Capture edge in RTL |
| --- | --- | --- |
| `dot4_pipe` | Inputs, four 8-bit products, output | `k + 2` |
| `dot4_wave` | Inputs, output | `k + 1` |

Here `k` is the launch edge. The kernels share the same multipliers and two-level adder tree. The product registers are the only architectural difference. Neither kernel has a reset, enable, or bypass on the data path.

[`parity_pipe` and `parity_wave`](rtl/parity.sv) provide a timing control with a balanced XOR tree. Both register `data[63:0]`, reduce eight bytes to eight parity bits, then reduce those bits to the registered output `result`. Only `parity_pipe` registers the intermediate bits. The capture edges match the table above.

## Streaming tile

[`dot4_tile`](rtl/dot4_tile.sv) multiplies a 2 × 4 matrix by a 4 × 2 matrix each cycle. Pack row `r` into `rows[16*r +: 16]` and column `c` into `cols[16*c +: 16]`. The dot product appears in `sums[10*(2*r + c) +: 10]`.

Set `PIPELINED=1` for the baseline (default) or `PIPELINED=0` for the wave candidate. Assert synchronous `rst` for one edge to clear pending validity. After that, `in_valid` marks each input and `out_valid` marks the corresponding result. Data advances even during reset and bubbles. There is no backpressure.

`VALID_LATENCY` delays validity by the number of cycles between launch and capture. Its default matches the RTL table. For a physically timed two-cycle wave, set `VALID_LATENCY=2` alongside `PIPELINED=0`. This changes the validity pipeline only.

## Check the design

From `wave-array`, run the [equivalence check](formal/equiv.sh) with Yosys on your path.

```sh
./formal/equiv.sh
```

For both dot product and parity, the SAT check proves that the baseline output equals the wave RTL output delayed by one clock. It starts from arbitrary register values and leaves every input unconstrained. After three rising edges the initial state has flushed out, so the same check applies at every subsequent edge. Look for `SAT proof finished - no model found: SUCCESS!`.

With `wave-lab` checked out alongside `wave-array`, run the [tile testbench](tb/dot4_tb.sv) on CAE.

```sh
../wave-lab/scripts/cae.sh wave-array
```

The expected marker is `PASS dot4_tb (520 cycles)`. The test compares both tiles against a matrix product reference and checks validity across bubbles and reset. The zero-delay RTL test covers functional behavior only.

For timing, synthesize each kernel top separately with the same library and constraints. Compare register count, area, and the clock period each can sustain. For a two-cycle wave, check that the latest data from edge `k` meets setup at `k + 2` and the earliest data from `k + 1` meets hold at that same edge. Include clock skew and uncertainty in both checks. Repeat for the dot product tile to account for shared input fanout.

For a downstream consumer that can stall, use the [ready/valid boundary](elastic/README.md) to reserve output space before launch. The tile keeps running while the boundary drains pending results.
