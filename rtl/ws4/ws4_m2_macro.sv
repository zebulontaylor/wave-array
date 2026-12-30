`timescale 1ns/1ps

// Optimized shared-generator, M=2 static capture Weight-Stationary hybrid surfing macros.
//   - ws4_m2_gen: shared timing & 1-bit slot-pointer generator (1 per 4- or 8-macro row).
//     Drives 50%-duty wave0/wave1 edges + 1-bit wtog/rtog pointers (4 wires total).
//   - ws4_m2_dot: lean 4-row x 1-col WS dot macro with:
//       * shared-inverter weight shift mux (no redundant per-bit inverters)
//       * 15x dlxtp_1 Bank 0 + 20x dlxtp_1 Bank 1 (M=2 static slots) + 2:1 mux
//       * local 3-stage stacked pulse choppers (narrow pulses never leave the macro)
//       * NO redundant output dq_* FFs (static slot latches feed downstream CSA directly)
//   - DOT_CYCLES = 3 (M = 2): capture hold is T <= E1_open(PVT) - th, giving a ~2:1 wide
//     frequency band [T_lo(PVT), T_hi(PVT)] across all 16 corners & intermediate PVT points.

`ifndef WS4_M2_TOP_MAPPED
module ws4_m2_gen (
    input  logic clk,
    input  logic rst,
    output logic wave0,
    output logic wave1,
    output logic wtog,
    output logic rtog
);
`ifdef WS4_M2_GEN_MAPPED
    wire clk_n, clk_int;
    (* keep = "true" *) sky130_fd_sc_hd__clkinv_4  u_clkinv  (.A(clk),   .Y(clk_n));
    (* keep = "true" *) sky130_fd_sc_hd__clkinv_4  u_clkroot (.A(clk_n), .Y(clk_int));

    wire rst_q0, rst_q1, rst_q2;
    (* keep = "true" *) sky130_fd_sc_hd__dfxtp_1 u_rst0 (.CLK(clk_int), .D(rst),    .Q(rst_q0));
    (* keep = "true" *) sky130_fd_sc_hd__dfxtp_1 u_rst1 (.CLK(clk_int), .D(rst_q0), .Q(rst_q1));
    (* keep = "true" *) sky130_fd_sc_hd__dfxtp_1 u_rst2 (.CLK(clk_int), .D(rst_q1), .Q(rst_q2));

    wire rst_a01, rst_a23, rst_drain;
    (* keep = "true" *) sky130_fd_sc_hd__and2_1 u_ra0 (.A(rst),     .B(rst_q0),  .X(rst_a01));
    (* keep = "true" *) sky130_fd_sc_hd__and2_1 u_ra1 (.A(rst_q1),  .B(rst_q2),  .X(rst_a23));
    (* keep = "true" *) sky130_fd_sc_hd__and2_1 u_ra2 (.A(rst_a01), .B(rst_a23), .X(rst_drain));

    wire rst_n, en_l, spine_in;
    (* keep = "true" *) sky130_fd_sc_hd__inv_2   u_rstn (.A(rst),     .Y(rst_n));
    (* keep = "true" *) sky130_fd_sc_hd__dlxtp_1 u_enl  (.GATE(clk_n), .D(rst_n), .Q(en_l));
    (* keep = "true" *) sky130_fd_sc_hd__and2_2  u_cg   (.A(clk_int), .B(en_l),  .X(spine_in));

    // Read toggle rtog: resets to 1 on rst=1 via nand2(rst_n, rtog_q), toggles when rst=0.
    //   Edge -1 (rst=1): rtog <= 1
    //   Edge 0  (rst=0): rtog <= 0
    //   Edge 1  (rst=0): rtog <= 1
    //   Edge 2  (rst=0): rtog <= 0 -> selects slot[0] (= launch 0) for edge 3 capture!
    //   Edge 3  (rst=0): rtog <= 1 -> selects slot[1] (= launch 1) for edge 4 capture!
    wire rtog_q, rtog_n, rtog_next;
    (* keep = "true" *) sky130_fd_sc_hd__nand2_1 u_rtd (.A(rst_n),  .B(rtog_q), .Y(rtog_next));
    (* keep = "true" *) sky130_fd_sc_hd__dfxtp_1 u_rt  (.CLK(clk_int), .D(rtog_next), .Q(rtog_q));
    (* keep = "true" *) sky130_fd_sc_hd__inv_2   u_ro0 (.A(rtog_q), .Y(rtog_n));
`ifdef WS4_M2_FAST
    // One driver sees all four columns, including ten mux selects per dot.
    (* keep = "true" *) sky130_fd_sc_hd__inv_8   u_ro1 (.A(rtog_n), .Y(rtog));
`else
    (* keep = "true" *) sky130_fd_sc_hd__inv_4   u_ro1 (.A(rtog_n), .Y(rtog));
`endif

    ws4_m2_gen_core u_core (
        .spine_in(spine_in),
        .rst_drain(rst_drain),
        .wave0(wave0),
        .wave1(wave1),
        .wtog(wtog)
    );
`else
    logic en_d1, en_d2, wtog_q, rtog_q;
    always_ff @(posedge clk) begin
        if (rst) begin
            en_d1  <= 1'b0;
            en_d2  <= 1'b0;
            wtog_q <= 1'b0;
            rtog_q <= 1'b1;
        end else begin
            en_d1  <= 1'b1;
            en_d2  <= en_d1;
            if (en_d2)
                wtog_q <= ~wtog_q;
            rtog_q <= ~rtog_q;
        end
    end
    assign wave0 = en_d1;
    assign wave1 = en_d2;
    assign wtog  = wtog_q;
    assign rtog  = rtog_q;
`endif
endmodule

module ws4_m2_dot (
    input  logic        clk,
    input  logic        w_load,
    input  logic [3:0]  w_in,
    input  logic [15:0] a,
    input  logic        wave0,
    input  logic        wave1,
    input  logic        wtog,
    input  logic        rtog,
    output logic [3:0]  w_out,
    output logic [9:0]  dot_q
);
    logic [15:0] w_q;
    logic [15:0] a_q;

`ifdef WS4_M2_DOT_MAPPED
    wire clk_n, clk_int;
    (* keep = "true" *) sky130_fd_sc_hd__clkinv_4  u_clkinv  (.A(clk),   .Y(clk_n));
    (* keep = "true" *) sky130_fd_sc_hd__bufinv_16 u_clkroot (.A(clk_n), .Y(clk_int));

    // Shared w_load inverter (1x inv_2 instead of 16 redundant inverters).
    wire w_load_n;
    (* keep = "true" *) sky130_fd_sc_hd__inv_2 u_wln (.A(w_load), .Y(w_load_n));

    wire [15:0] w_shift = {w_q[11:0], w_in};
    for (genvar b = 0; b < 16; b++) begin : gen_in
        wire wd_n, wd;
        (* keep = "true" *) sky130_fd_sc_hd__a22oi_1 u_wm (.A1(w_q[b]), .A2(w_load_n), .B1(w_shift[b]), .B2(w_load), .Y(wd_n));
        (* keep = "true" *) sky130_fd_sc_hd__inv_1   u_wi (.A(wd_n), .Y(wd));
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_wq (.CLK(clk_int), .D(wd),   .Q(w_q[b]));
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_aq (.CLK(clk_int), .D(a[b]), .Q(a_q[b]));
    end

    // Lean M=2 P30 region: 15x dlxtp_1 Bank 0 + local choppers + 20x dlxtp_1 Bank 1 + 2:1 mux.
    // Outputs directly from the static 2-slot capture latches through the 2:1 mux (no dq_* FFs!).
    ws4_m2_dot_region region (
`ifdef WS4_M2_FAST
        .clk(clk_int),
`endif
        .a(a_q),
        .w(w_q),
        .wave0(wave0),
        .wave1(wave1),
        .wtog(wtog),
        .rtog(rtog),
        .dot(dot_q)
    );
`else
    wire [15:0] w_d = w_load ? {w_q[11:0], w_in} : w_q;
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

`ifdef WS4_M2_FAST
    // The physical compressor registers intermediate sums. Delay the
    // complete RTL dot by the same two edges before selecting a slot.
    logic [9:0] front0, front1;
    always_ff @(posedge clk) begin
        front0 <= comb_dot;
        front1 <= front0;
    end
    wire [9:0] pulse_in = front1;
`else
    wire [9:0] pulse_in = comb_dot;
`endif
    logic [9:0] pipe_d1;
    logic [9:0] slot0, slot1;
    always_ff @(posedge clk) begin
        pipe_d1 <= pulse_in;
        if (wave1) begin
            if (!wtog) slot0 <= pipe_d1;
            else       slot1 <= pipe_d1;
        end
    end
    assign dot_q = rtog ? slot1 : slot0;
`endif

    assign w_out = w_q[15:12];
endmodule
`endif

// 4-column shared-generator WS cluster (1x ws4_m2_gen amortized across 4x ws4_m2_dot = 16 MACs/cycle).
module ws4_m2_cluster (
    input  logic        clk,
    input  logic        rst,
    input  logic        w_load,
    input  logic [15:0] w_in,
    input  logic [15:0] a,
    output logic [15:0] w_out,
    output logic [39:0] dot_q
);
    wire wave0, wave1, wtog, rtog;

    ws4_m2_gen u_gen (
        .clk(clk),
        .rst(rst),
        .wave0(wave0),
        .wave1(wave1),
        .wtog(wtog),
        .rtog(rtog)
    );

    for (genvar c = 0; c < 4; c++) begin : gen_col
        ws4_m2_dot u_dot (
            .clk(clk),
            .w_load(w_load),
            .w_in(w_in[4*c +: 4]),
            .a(a),
            .wave0(wave0),
            .wave1(wave1),
            .wtog(wtog),
            .rtog(rtog),
            .w_out(w_out[4*c +: 4]),
            .dot_q(dot_q[10*c +: 10])
        );
    end
endmodule
