`timescale 1ns/1ps

// Self-tracked, PVT-continuous 4-row x 1-col Weight-Stationary hybrid surfing macro.
// Eliminates external fast/eval roots and the k*T bandpass capture window:
//   - Launch FFs (aq_*, wq_*) launch on clk rising edge n.
//   - Internal alternating-stage matched replica spine + local stacked pulse choppers
//     generate PVT-tracked Bank 0 (E0) and Bank 1 (E1) latch strobes from clk_int.
//   - Bank 0 uses 15 static transparent latches (dlxtp_1) on the proved P30 cut.
//   - Bank 1 uses a 3-slot (M = DOT_CYCLES = 3) E1-strobed static latch bank with a
//     glitches-free master-slave write ring (wslot) and synchronous 3:1 read mux feeding
//     output capture FFs (dq_*), turning every timing constraint into a one-sided
//     lower bound T >= T_min(PVT) with zero upper bound on T.
module ws4_pvt_macro (
    input  logic        clk,
    input  logic        rst,
    input  logic        w_load,
    input  logic [3:0]  w_in,
    input  logic [15:0] a,
    output logic [3:0]  w_out,
    output logic [9:0]  dot_q
);
    logic [15:0] w_q;
    logic [15:0] a_q;
    wire  [15:0] w_d = w_load ? {w_q[11:0], w_in} : w_q;

`ifdef WS4_PVT_MAPPED
    // Alternating inverting clock root: clk_n leads clk_int by 1 stage so en_l closes
    // before clk_int rises (glitch-free ICG for the replica spine).
    wire clk_n, clk_int;
    (* keep = "true" *) sky130_fd_sc_hd__clkinv_4  u_clkinv  (.A(clk),   .Y(clk_n));
    (* keep = "true" *) sky130_fd_sc_hd__bufinv_16 u_clkroot (.A(clk_n), .Y(clk_int));

    for (genvar b = 0; b < 16; b++) begin : gen_in
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_wq (.CLK(clk_int), .D(w_d[b]), .Q(w_q[b]));
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_aq (.CLK(clk_int), .D(a[b]),   .Q(a_q[b]));
    end

    // Synchronous reset drain detector and 3-state 1-hot read pointer (rslot_q).
    // Hold rst high for >= 4 cycles so the replica spine drains before rst_drain resets wslot.
    wire rst_q0, rst_q1, rst_q2;
    (* keep = "true" *) sky130_fd_sc_hd__dfxtp_1 u_rst0 (.CLK(clk_int), .D(rst),    .Q(rst_q0));
    (* keep = "true" *) sky130_fd_sc_hd__dfxtp_1 u_rst1 (.CLK(clk_int), .D(rst_q0), .Q(rst_q1));
    (* keep = "true" *) sky130_fd_sc_hd__dfxtp_1 u_rst2 (.CLK(clk_int), .D(rst_q1), .Q(rst_q2));

    wire rst_a01, rst_a23, rst_drain;
    (* keep = "true" *) sky130_fd_sc_hd__and2_1 u_ra0 (.A(rst),     .B(rst_q0),  .X(rst_a01));
    (* keep = "true" *) sky130_fd_sc_hd__and2_1 u_ra1 (.A(rst_q1),  .B(rst_q2),  .X(rst_a23));
    (* keep = "true" *) sky130_fd_sc_hd__and2_1 u_ra2 (.A(rst_a01), .B(rst_a23), .X(rst_drain));

    // Glitch-free clock gate into the replica spine: en_l latches ~rst while clk_int = 0.
    wire rst_n, en_l, spine_in;
    (* keep = "true" *) sky130_fd_sc_hd__inv_2   u_rstn  (.A(rst),     .Y(rst_n));
    (* keep = "true" *) sky130_fd_sc_hd__dlxtp_1 u_enl   (.GATE(clk_n), .D(rst_n), .Q(en_l));
    (* keep = "true" *) sky130_fd_sc_hd__and2_2  u_cg    (.A(clk_int), .B(en_l),  .X(spine_in));

    // Read pointer rslot_q[2:0]: resets to 3'b001 on rst, rotates left each cycle.
    // On launch 0 (edge 0, rst=0): 001 -> 010 (edge 0) -> 100 (edge 1) -> 001 (edge 2),
    // selecting slot[0] for dq_* capture on edge 3 (DOT_CYCLES = 3).
    wire [2:0] rslot_q, rslot_d;
    assign rslot_d[0] = rst | rslot_q[2];
    assign rslot_d[1] = rst_n & rslot_q[0];
    assign rslot_d[2] = rst_n & rslot_q[1];
    for (genvar m = 0; m < 3; m++) begin : gen_rslot
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_1 u_rs (.CLK(clk_int), .D(rslot_d[m]), .Q(rslot_q[m]));
    end

    // Self-tracked P30 datapath + matched replica spine + 3-slot static capture bank.
    wire [9:0] mux_dot;
    ws4_pvt_region region (
        .a(a_q),
        .w(w_q),
        .spine_in(spine_in),
        .rst_drain(rst_drain),
        .rslot(rslot_q),
        .dot(mux_dot)
    );

    for (genvar b = 0; b < 10; b++) begin : gen_out
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_1 u_dq (.CLK(clk_int), .D(mux_dot[b]), .Q(dot_q[b]));
    end
`else
    // Cycle-accurate behavioral model of the 3-slot self-tracked capture protocol
    // (models exact wslot/rslot indexing and DOT_CYCLES = 3 behavior after >= 4 cycles of rst).
    always_ff @(posedge clk) begin
        w_q <= w_d;
        a_q <= a;
    end

    logic [7:0] p [0:3];
    for (genvar r = 0; r < 4; r++) begin : gen_mul
        assign p[r] = a_q[4*r +: 4] * w_q[4*r +: 4];
    end
    wire [8:0] lo = {1'b0, p[0]} + {1'b0, p[1]};
    wire [8:0] hi = {1'b0, p[2]} + {1'b0, p[3]};
    wire [9:0] comb_dot = {1'b0, lo} + {1'b0, hi};

    // Model the traveling wave arriving at slot[wslot] after 2 cycles of combinational
    // flight (so launch n is captured in slot[n mod 3] before edge n+3).
    logic [9:0] pipe_d1;
    logic [9:0] slot [0:2];
    logic [2:0] wslot_q;
    logic [2:0] rslot_q;
    logic       en_d1, en_d2;

    always_ff @(posedge clk) begin
        if (rst) begin
            en_d1   <= 1'b0;
            en_d2   <= 1'b0;
            wslot_q <= 3'b001;
            rslot_q <= 3'b001;
        end else begin
            en_d1   <= 1'b1;
            en_d2   <= en_d1;
            pipe_d1 <= comb_dot;
            if (en_d2) begin
                if (wslot_q[0]) slot[0] <= pipe_d1;
                if (wslot_q[1]) slot[1] <= pipe_d1;
                if (wslot_q[2]) slot[2] <= pipe_d1;
                wslot_q <= {wslot_q[1:0], wslot_q[2]};
            end
            rslot_q <= {rslot_q[1:0], rslot_q[2]};
        end
    end

    wire [9:0] mux_dot = ({10{rslot_q[0]}} & slot[0])
                       | ({10{rslot_q[1]}} & slot[1])
                       | ({10{rslot_q[2]}} & slot[2]);

    always_ff @(posedge clk)
        dot_q <= mux_dot;
`endif

    assign w_out = w_q[15:12];
endmodule
