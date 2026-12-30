`timescale 1ns/1ps

module check_m2_fast_drain (
    input  logic        clk,
    input  logic        rst,
    input  logic        load_d,
    input  logic [63:0] col_s,
    input  logic [59:0] col_c,
    output logic        ok
);
    logic load_q;
    always_ff @(posedge clk)
        load_q <= load_d;

    wire ref_valid, dut_valid;
    wire [1:0] ref_col, dut_col;
    wire [15:0] ref_sum, dut_sum;
    ws_drain_cpa reference (
        .clk(clk), .rst(rst), .load_slot({4{load_q}}),
        .col_s(col_s), .col_c(col_c),
        .out_valid(ref_valid), .out_col(ref_col), .out_sum(ref_sum)
    );
    ws4_m2_fast_drain candidate (
        .clk(clk), .rst(rst), .load_d(load_d),
        .col_s(col_s), .col_c(col_c),
        .out_valid(dut_valid), .out_col(dut_col), .out_sum(dut_sum)
    );

    assign ok = (ref_valid == dut_valid) &&
                (!ref_valid || (ref_col == dut_col && ref_sum == dut_sum));
endmodule
