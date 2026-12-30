# Wave array

For signed matrix multiplication, the [INT8 systolic array](rtl/int8/README.md) streams four multiply-accumulates per lane clock into 24-bit or 32-bit sums.

The dot product kernels sum four unsigned 4-bit products. Each accepts a new pair of vectors on every rising edge of `clk`. Lane `i` occupies bits `4*i +: 4` of each 16-bit input `a` and `b`. The 10-bit output `sum` holds the full result, up to 900.

| Top | Registers | Capture edge in RTL |
| --- | --- | --- |
| [`dot4_pipe`](rtl/dot4.sv) | Inputs, four 8-bit products, output | `k + 2` |
| [`dot4cut_pipe`](rtl/dot4cut.sv) | Inputs, four high nibbles and a 6-bit low sum, output | `k + 2` |
| [`dot4_wave`](rtl/dot4.sv) | Inputs, output | `k + 1` |
| [`dot4csa_wave`](rtl/dot4csa.sv) | Inputs, output | `k + 1` |
| [`dot4compact_wave`](rtl/dot4compact.sv) | Inputs, output | `k + 1` |

Here `k` is the launch edge. The data paths have no reset, enable or bypass. The original `dot4_pipe` and `dot4_wave` share the same multipliers and two-level adder tree in RTL. Only `dot4_pipe` registers the products.

`dot4cut_pipe` adds the four low product nibbles before the midpoint. This sum fits in six bits. The second stage adds its upper two bits to the four high nibbles, reducing midpoint storage from 32 to 22 bits.

`dot4csa_wave` groups partial products from adjacent lanes and adjacent multiplier bits. Each compressor replaces four rows with two rows of the same total value. The carry row already includes the left shift, so the final addition is simply `s + c`.

`dot4compact_wave` groups all 64 one-bit products by weight. Each adder keeps its sum in the current column and sends its carry to the next. Even columns use active-low inputs, so an inverting carry gate can drive the next column directly. Each final sum bit is active high.

Use the default RTL for simulation. The [SKY130 mapper](../wave-physical/scripts/screen.py) defines `SKY130_COMPACT` for the single kernel. That implementation shares the first XOR between sum and carry and connects late operands to the third input. The [mapped equivalence check](../wave-physical/equiv/tile.py) compares the cell logic with the default RTL.

## Weight-stationary array

[`ws4_array`](rtl/ws4/ws4_array.sv) has 16 processing elements (PEs).
Each PE holds a 4-bit weight, multiplies it by an unsigned 4-bit activation
and adds the product to its column's partial sum. Set `PE_GROUP` to choose
where data crosses a register. Inside each square group the arithmetic
is combinational. Weight storage stays local to each PE.

| `PE_GROUP` | Physical variant | Boundary registers | Dot capture | First output |
| ---: | --- | --- | ---: | ---: |
| 1 | `group1` | Every PE | 7 cycles | 12 cycles |
| 2 | `group2` | Each 2×2 block | 3 cycles | 8 cycles |
| 4 | `group4` | Outer 4×4 edges | 1 cycle | 6 cycles |

For example, `ws4_array #(.PE_GROUP(2))` has two groups per side. The
upper-left group starts at launch, the upper-right and lower-left groups
start one clock later, and the lower-right group starts two clocks later.
The mesh delays the left columns' results one clock to align the four dots.
The default `PE_GROUP=0` selects the column-dot design, where `DOT_CYCLES`
sets the latency. Its single-cycle `pipe1` implementation uses the compact
dot circuit. See the [routed comparison](../wave-lab/reports/ws4/README.md).

Assert `rst` on a rising edge to flush pending results. Load four rows,
bottom first, by asserting `w_load` with weight column `c` in
`w_in[4*c +: 4]`. A concurrent launch uses the shifted weights.
Each `in_valid` edge accepts all four activations, with row `r` in
`a[4*r +: 4]`. The separate `a_east` register always samples `a`.
Mark the first and last valid launches of a matrix with `in_first` and
`in_last`. Space valid last launches at least four clocks apart so the
shared drain can emit all four columns. The table counts from that last
launch to `out_valid` for column 0. Columns 1–3 follow on successive
clocks. Each `out_sum` is the column total modulo 65,536.

## Smaller kernels

[`parity_pipe` and `parity_wave`](rtl/parity.sv) provide a timing control with a balanced XOR tree. Both register `data[63:0]`, reduce eight bytes to eight parity bits, then reduce those bits to the registered output `result`. Only `parity_pipe` registers the intermediate bits.

[`small_hd_pipe` and `small_hd_wave`](rtl/small_hd.sv) compute four independent Hamming distances. For each lane `i` from 0 to 3, `result[2*i +: 2]` counts the differing bits between `a[3*i +: 3]` and `b[3*i +: 3]`. Only `small_hd_pipe` registers the 12 mismatch bits. Both smaller kernels follow the same RTL capture convention as the dot products.

## Streaming tile

[`dot4_tile`](rtl/dot4_tile.sv) multiplies a 2 × 4 matrix by a 4 × 2 matrix each cycle. Pack row `r` into `rows[16*r +: 16]` and column `c` into `cols[16*c +: 16]`. The dot product appears in `sums[10*(2*r + c) +: 10]`.

Set `PIPELINED=1` for `dot4_pipe` (default) or `PIPELINED=0` for `dot4_wave`. Assert synchronous `rst` for one edge to clear pending validity. After that, `in_valid` marks each input and `out_valid` marks the corresponding result. Data advances even during reset and bubbles. If the consumer can stall, use [`elastic_tile`](elastic/README.md) to reserve output space before launch.

`VALID_LATENCY` delays validity by the number of cycles between launch and capture. Its default matches the RTL table. For a physically timed two-cycle wave, set `VALID_LATENCY=2` alongside `PIPELINED=0`. This changes the validity pipeline only.

## Data-only tiles

The data-only tiles use the same matrix packing as `dot4_tile` and launch every clock without validity or reset ports. Each row and column feeds two dot products. `tiled_wave` shares those input registers explicitly. In the other tiles, identical input registers can merge after flattening. Each mapped tile has 64 launch bits and 40 capture bits.

| Top | Four copies of | Midpoint bits | Capture edge in RTL |
| --- | --- | ---: | --- |
| [`tiled_pipe`](rtl/tiled.sv) | `dot4cut_pipe` | 88 | `k + 2` |
| [`tiled_wave`](rtl/tiled.sv) | Original `dot4_wave` arithmetic | 0 | `k + 1` |
| [`tiledcsa_wave`](rtl/tiledcsa.sv) | `dot4csa_wave` | 0 | `k + 1` |
| [`tiledcompact_wave`](rtl/tiledcompact.sv) | `dot4compact_wave` | 0 | `k + 1` |

Read [`dot4.sv`](rtl/dot4.sv) and [`dot4cut.sv`](rtl/dot4cut.sv) with [`tiled.sv`](rtl/tiled.sv). Read [`dot4csa.sv`](rtl/dot4csa.sv) with [`tiledcsa.sv`](rtl/tiledcsa.sv), or [`dot4compact.sv`](rtl/dot4compact.sv) with [`tiledcompact.sv`](rtl/tiledcompact.sv). The [clock controller](calibration/README.md) handles startup and drain outside the arithmetic.

## Check the design

From `wave-array`, run the arithmetic proofs with Python 3.10+ and Yosys on your path.

```sh
./formal/equiv.sh
./formal/dot4cut.sh
yosys -s formal/dot4csa.ys
python3 -B formal/compact.py
./formal/small_hd.sh
./formal/tiled.sh
```

The SAT checks start from arbitrary register values and leave the operands unconstrained. Three rising edges flush the initial state. Look for `SAT proof finished - no model found: SUCCESS!` for each SAT check.

- [`equiv.sh`](formal/equiv.sh) compares the original dot product and parity pipelines with their wave outputs delayed by one clock.
- [`dot4cut.sh`](formal/dot4cut.sh) compares both registered dot products at the same edge.
- [`dot4csa.ys`](formal/dot4csa.ys) proves each lane pair and their final merge, then uses those three facts to compare the delayed wave result with `dot4_pipe`.
- [`compact.py`](formal/compact.py) expands the flattened RTL into weighted bit products. It checks register boundaries, rules out overflow at each adder and compares every bit weight with the unsigned dot product. Expect `weighted product identity proved` for both the kernel and tile.
- [`small_hd.sh`](formal/small_hd.sh) compares both Hamming kernels with the sum of single-bit mismatches. To check the routed logic, set [`SKY130HD`](../wave-physical/README.md) and pass the routed pipeline netlist followed by the routed wave netlist.
- [`tiled.sh`](formal/tiled.sh) compares all four sums in `tiled_pipe` and `tiled_wave` with the registered streaming tile. For `tiledcsa_wave` it checks row and column wiring against four copies of the kernel proven by `dot4csa.ys`.

With `wave-lab` checked out alongside `wave-array`, run the RTL tests on CAE.

```sh
../wave-lab/scripts/cae.sh wave-array
../wave-lab/scripts/cae.sh wave-small
../wave-lab/scripts/cae.sh wave-tiled
```

| Expected marker | Coverage |
| --- | --- |
| [`PASS dot4_tb (520 cycles)`](tb/dot4_tb.sv) | Both streaming tiles against a matrix reference, including bubbles and reset. Row 0 and column 0 also drive the two experimental kernels through consecutive zero, carry and full-scale cases. |
| [`PASS small_hd_tb (10000 launches)`](tb/small_hd_tb.sv) | All 4096 mismatch patterns and additional operand pairs. |
| [`PASS tiled_tb (10000 launches per tile)`](tb/tiled_tb.sv) | Four independent reference sums per launch, including walking input bits and back-to-back full-scale and zero operands. |

For timing, synthesize each kernel top separately with the same library and constraints. Compare register count, area, and the clock period each can sustain. For a two-cycle wave, check that the latest data from edge `k` meets setup at `k + 2` and the earliest data from `k + 1` meets hold at that same edge. Include clock skew and uncertainty in both checks. Repeat for the dot product tile to account for shared input fanout.
