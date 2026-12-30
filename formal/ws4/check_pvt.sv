`timescale 1ns/1ps

// Formal equivalence harness comparing ws4_pvt_macro against golden ws4_dot_macro (DOT_CYCLES=3)
// across arbitrary activation streams, weight loads, and post-reset continuous streaming.
module ws4_pvt_macro_check (
    input  logic        clk,
    input  logic        rst,
    input  logic        w_load,
    input  logic [3:0]  w_in,
    input  logic [15:0] a,
    output logic        dot_ok,
    output logic        wout_ok
);
    wire [3:0] w_out_ref, w_out_dut;
    wire [9:0] dot_ref,   dot_dut;

    ws4_dot_macro #(.DOT_CYCLES(3)) u_ref (
        .clk(clk),
        .w_load(w_load),
        .w_in(w_in),
        .a(a),
        .w_out(w_out_ref),
        .dot_q(dot_ref)
    );

    ws4_pvt_macro u_dut (
        .clk(clk),
        .rst(rst),
        .w_load(w_load),
        .w_in(w_in),
        .a(a),
        .w_out(w_out_dut),
        .dot_q(dot_dut)
    );

    // Track cycles since rst deasserted: after 3 cycles of valid flight, dot_dut must match dot_ref.
    logic [2:0] age;
    always_ff @(posedge clk) begin
        if (rst)
            age <= 3'd0;
        else if (age < 3'd4)
            age <= age + 3'd1;
    end

    assign wout_ok = (age == 3'd0) || (w_out_dut === w_out_ref);
    assign dot_ok  = (age < 3'd4) || (dot_dut === dot_ref);
endmodule
