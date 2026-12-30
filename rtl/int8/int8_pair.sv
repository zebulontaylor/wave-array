`timescale 1ns/1ps

// Each lane owns its matrix state and its clock and pulse trees. The source
// alternates launches by phasing the two clocks half a period apart.
module int8_pair (
    input  wire [1:0] clk, rst, in_valid, in_first, in_last,
    input  wire [1:0][15:0] a, b,
    output wire [1:0] out_valid,
`ifdef INT8_ACC24
    output wire [1:0][95:0] sums
`else
    output wire [1:0][127:0] sums
`endif
`ifdef INT8_SURF
    , input wire [1:0][3:0] fast0, eval0, fast1, eval1
`endif
);
    int8_array lane0 (
        .clk(clk[0]), .rst(rst[0]),
        .in_valid(in_valid[0]), .in_first(in_first[0]), .in_last(in_last[0]),
        .a(a[0]), .b(b[0]), .out_valid(out_valid[0]), .sums(sums[0])
`ifdef INT8_SURF
        , .fast0(fast0[0]), .eval0(eval0[0]), .fast1(fast1[0]), .eval1(eval1[0])
`endif
    );
    int8_array lane1 (
        .clk(clk[1]), .rst(rst[1]),
        .in_valid(in_valid[1]), .in_first(in_first[1]), .in_last(in_last[1]),
        .a(a[1]), .b(b[1]), .out_valid(out_valid[1]), .sums(sums[1])
`ifdef INT8_SURF
        , .fast0(fast0[1]), .eval0(eval0[1]), .fast1(fast1[1]), .eval1(eval1[1])
`endif
    );
endmodule
