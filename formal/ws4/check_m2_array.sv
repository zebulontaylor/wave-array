`timescale 1ns/1ps

// Compare the M2 shell with a registered dot of the same latency.
module check_m2_array #(parameter integer DOT_CYCLES = 2) (
    input  logic        clk,
    input  logic        rst,
    input  logic        w_load,
    input  logic [15:0] w_in,
    input  logic        in_valid,
    input  logic        in_first,
    input  logic        in_last,
    input  logic [15:0] a,
    output logic        ok
);
    wire [15:0] ref_ae, dut_ae;
    wire        ref_ov, dut_ov;
    wire [1:0]  ref_oc, dut_oc;
    wire [15:0] ref_os, dut_os;

    ws4_macro_array #(.DOT_CYCLES(DOT_CYCLES)) u_ref (
        .clk(clk), .rst(rst), .w_load(w_load), .w_in(w_in),
        .in_valid(in_valid), .in_first(in_first), .in_last(in_last), .a(a),
        .a_east(ref_ae), .out_valid(ref_ov), .out_col(ref_oc), .out_sum(ref_os)
    );

    ws4_m2_array4 u_dut (
        .clk(clk), .rst(rst), .w_load(w_load), .w_in(w_in),
        .in_valid(in_valid), .in_first(in_first), .in_last(in_last), .a(a),
        .a_east(dut_ae), .out_valid(dut_ov), .out_col(dut_oc), .out_sum(dut_os)
    );

    // Track 4 cycles after rst deasserts so both pipelines are synchronized.
    logic [2:0] post_rst;
    always_ff @(posedge clk) begin
        if (rst)
            post_rst <= 3'd0;
        else if (post_rst < 3'd4)
            post_rst <= post_rst + 3'd1;
    end

    wire armed = !rst && (post_rst == 3'd4);
    wire sum_match = !ref_ov || ((dut_oc == ref_oc) && (dut_os == ref_os));
    assign ok = !armed || ((dut_ae == ref_ae) && (dut_ov == ref_ov) && sum_match);
endmodule
