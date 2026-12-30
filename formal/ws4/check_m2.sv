`timescale 1ns/1ps

// Formal equivalence harness comparing ws4_m2_cluster (1 shared generator + 4 M=2 dot macros
// with NO output dq_* FFs, captured by a downstream FF on edge n+3 like ws4_fast_csa_acc)
// against 4 golden ws4_dot_macro #(.DOT_CYCLES(3)) instances.
module ws4_m2_cluster_check (
    input  logic        clk,
    input  logic        rst,
    input  logic        w_load,
    input  logic [15:0] w_in,
    input  logic [15:0] a,
    output logic        dot_ok,
    output logic        wout_ok
);
    wire [15:0] w_out_dut;
    wire [39:0] dot_comb_dut;
    logic [39:0] dot_cap_dut;

    ws4_m2_cluster u_dut (
        .clk(clk),
        .rst(rst),
        .w_load(w_load),
        .w_in(w_in),
        .a(a),
        .w_out(w_out_dut),
        .dot_q(dot_comb_dut)
    );

    // Models the downstream CSA/accumulator register capturing dot_q on edge n+3.
    always_ff @(posedge clk)
        dot_cap_dut <= dot_comb_dut;

    wire [15:0] w_out_ref;
    wire [39:0] dot_ref;
    for (genvar c = 0; c < 4; c++) begin : gen_ref
        ws4_dot_macro #(.DOT_CYCLES(3)) u_ref (
            .clk(clk),
            .w_load(w_load),
            .w_in(w_in[4*c +: 4]),
            .a(a),
            .w_out(w_out_ref[4*c +: 4]),
            .dot_q(dot_ref[10*c +: 10])
        );
    end

    logic [2:0] age;
    always_ff @(posedge clk) begin
        if (rst)
            age <= 3'd0;
        else if (age < 3'd4)
            age <= age + 3'd1;
    end

    assign wout_ok = (age == 3'd0) || (w_out_dut === w_out_ref);
    assign dot_ok  = (age < 3'd4) || (dot_cap_dut === dot_ref);
endmodule
