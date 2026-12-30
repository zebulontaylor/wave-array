`timescale 1ns/1ps

// 8-column shared-generator cluster (1x ws4_m2_gen amortized across 8x ws4_m2_dot = 32 MACs/cycle).
module ws4_m2_cluster8 (
    input  logic        clk,
    input  logic        rst,
    input  logic        w_load,
    input  logic [31:0] w_in,
    input  logic [15:0] a,
    output logic [31:0] w_out,
    output logic [79:0] dot_q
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

    for (genvar c = 0; c < 8; c++) begin : gen_col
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

// Each launch feeds four columns sharing one local timing generator.
// WS4_M2_FAST adds two compressor registers and a register before each
// accumulator. The control tags follow the same five-cycle path.
module ws4_m2_array4 (
    input  logic        clk,
    input  logic        rst,
    input  logic        w_load,
    input  logic [15:0] w_in,
    input  logic        in_valid,
    input  logic        in_first,
    input  logic        in_last,
    input  logic [15:0] a,
    output logic [15:0] a_east,
    output logic        out_valid,
    output logic [1:0]  out_col,
    output logic [15:0] out_sum
);
`ifdef WS4_M2_FAST
    localparam integer TAG_DEPTH = 5;
`else
    localparam integer TAG_DEPTH = 2;
`endif

    logic [15:0] a_east_q;
    always_ff @(posedge clk)
        a_east_q <= a;
    assign a_east = a_east_q;

    logic [2:0] tags_q [0:TAG_DEPTH-1];
    logic       last_q;
`ifndef WS4_M2_FAST
    logic [3:0] load_slot_q;
`endif
    wire        last_fire = !rst && tags_q[TAG_DEPTH-1][2] && tags_q[TAG_DEPTH-1][0];
    wire        v_d   = rst ? 1'b0 : tags_q[TAG_DEPTH-1][2];
    wire        clr_d = rst ? 1'b0 : (tags_q[TAG_DEPTH-1][2] && tags_q[TAG_DEPTH-1][1]);

    always_ff @(posedge clk) begin
        if (rst) begin
            for (int i = 0; i < TAG_DEPTH; i++)
                tags_q[i] <= 3'b0;
            last_q <= 1'b0;
        end else begin
            tags_q[0] <= {in_valid, in_first, in_last};
            for (int i = 1; i < TAG_DEPTH; i++)
                tags_q[i] <= tags_q[i-1];
            last_q <= last_fire;
        end
    end

    wire load_d = !rst && last_q;
`ifndef WS4_M2_FAST
`ifdef WS4_M2_TOP_MAPPED
    for (genvar k = 0; k < 4; k++) begin : gen_ld
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_ld (.CLK(clk), .D(load_d), .Q(load_slot_q[k]));
    end
`else
    always_ff @(posedge clk)
        load_slot_q <= {4{load_d}};
`endif
`endif

    wire wave0, wave1, wtog, rtog;
    ws4_m2_gen u_gen (
        .clk(clk),
        .rst(rst),
        .wave0(wave0),
        .wave1(wave1),
        .wtog(wtog),
        .rtog(rtog)
    );

    wire [63:0] col_s;
    wire [59:0] col_c;

    for (genvar c = 0; c < 4; c++) begin : gen_col
        wire [3:0] w_unused;
        wire [9:0] dot_q;
        logic      v_q, clr_lo_q, clr_hi_q;

`ifdef WS4_M2_TOP_MAPPED
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_vq     (.CLK(clk), .D(v_d),   .Q(v_q));
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_clrloq (.CLK(clk), .D(clr_d), .Q(clr_lo_q));
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_clrhiq (.CLK(clk), .D(clr_d), .Q(clr_hi_q));
`else
        always_ff @(posedge clk) begin
            v_q      <= v_d;
            clr_lo_q <= clr_d;
            clr_hi_q <= clr_d;
        end
`endif

        ws4_m2_dot u_dot (
            .clk(clk),
            .w_load(w_load),
            .w_in(w_in[4*c +: 4]),
            .a(a),
            .wave0(wave0),
            .wave1(wave1),
            .wtog(wtog),
            .rtog(rtog),
            .w_out(w_unused),
            .dot_q(dot_q)
        );

`ifdef WS4_M2_FAST
        logic [9:0] term;
        always_ff @(posedge clk)
            term <= dot_q;
`else
        wire [9:0] term = dot_q;
`endif
        ws4_fast_csa_acc #(.TERM_W(10)) u_acc (
            .clk(clk),
            .valid_q(v_q),
            .clear_lo_q(clr_lo_q),
            .clear_hi_q(clr_hi_q),
            .term_q(term),
            .s_q(col_s[16*c +: 16]),
            .c_q(col_c[15*c +: 15])
        );
    end

`ifdef WS4_M2_FAST
    ws4_m2_fast_drain u_drain (
        .clk(clk),
        .rst(rst),
        .load_d(load_d),
`else
    ws_drain_cpa #(.N_COLS(4), .COL_W(2)) u_drain (
        .clk(clk),
        .rst(rst),
        .load_slot(load_slot_q),
`endif
        .col_s(col_s),
        .col_c(col_c),
        .out_valid(out_valid),
        .out_col(out_col),
        .out_sum(out_sum)
    );
endmodule

// 8x8 Weight-Stationary systolic array (64 MACs/cycle = 2x8 = 16 ws4_m2_dot + 4x ws4_m2_gen).
// Uses 1 shared ws4_m2_gen per 4-macro half-row (exact 4-macro fanout proven 48/48 OCV!).
// Array latency equals ws8_macro_array #(.DOT_CYCLES(2)) with ZERO external pulse ports!
module ws4_m2_array8 (
    input  logic        clk,
    input  logic        rst,
    input  logic        w_load,
    input  logic [31:0] w_in,
    input  logic        in_valid,
    input  logic        in_first,
    input  logic        in_last,
    input  logic [31:0] a,
    output logic [31:0] a_east,
    output logic        out_valid,
    output logic [2:0]  out_col,
    output logic [15:0] out_sum
);
    localparam integer TAG_DEPTH = 2 + 5; // DOT_CYCLES=2 + 5 cycles for ws8_pair_add

    logic [31:0] a_east_q;
    always_ff @(posedge clk)
        a_east_q <= a;
    assign a_east = a_east_q;

    logic [2:0] tags_q [0:TAG_DEPTH-1];
    logic       last_q;
    logic [7:0] load_slot_q;
    wire        last_fire = !rst && tags_q[TAG_DEPTH-1][2] && tags_q[TAG_DEPTH-1][0];
    wire        v_d   = rst ? 1'b0 : tags_q[TAG_DEPTH-1][2];
    wire        clr_d = rst ? 1'b0 : (tags_q[TAG_DEPTH-1][2] && tags_q[TAG_DEPTH-1][1]);

    always_ff @(posedge clk) begin
        if (rst) begin
            for (int i = 0; i < TAG_DEPTH; i++)
                tags_q[i] <= 3'b0;
            last_q <= 1'b0;
        end else begin
            tags_q[0] <= {in_valid, in_first, in_last};
            for (int i = 1; i < TAG_DEPTH; i++)
                tags_q[i] <= tags_q[i-1];
            last_q <= last_fire;
        end
    end

    wire load_d = !rst && last_q;
`ifdef WS4_M2_TOP_MAPPED
    for (genvar k = 0; k < 8; k++) begin : gen_ld
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_ld (.CLK(clk), .D(load_d), .Q(load_slot_q[k]));
    end
`else
    always_ff @(posedge clk)
        load_slot_q <= {8{load_d}};
`endif

    // 4 shared ws4_m2_gen instances (2 rows x 2 4-col half-rows: g_r0_l, g_r0_r, g_r1_l, g_r1_r).
    wire [3:0] wave0, wave1, wtog, rtog;
    for (genvar g = 0; g < 4; g++) begin : gen_g
        ws4_m2_gen u_gen (
            .clk(clk),
            .rst(rst),
            .wave0(wave0[g]),
            .wave1(wave1[g]),
            .wtog(wtog[g]),
            .rtog(rtog[g])
        );
    end

    wire [127:0] col_s;
    wire [119:0] col_c;

    for (genvar c = 0; c < 8; c++) begin : gen_col
        localparam integer G_TOP = (c < 4) ? 0 : 1;
        localparam integer G_BOT = (c < 4) ? 2 : 3;

        wire [3:0]  w_mid, w_unused;
        wire [9:0]  dot_top, dot_bot;
        wire [10:0] dot_sum;
        logic       v_q, clr_lo_q, clr_hi_q;

`ifdef WS4_M2_TOP_MAPPED
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_vq     (.CLK(clk), .D(v_d),   .Q(v_q));
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_clrloq (.CLK(clk), .D(clr_d), .Q(clr_lo_q));
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_clrhiq (.CLK(clk), .D(clr_d), .Q(clr_hi_q));
`else
        always_ff @(posedge clk) begin
            v_q      <= v_d;
            clr_lo_q <= clr_d;
            clr_hi_q <= clr_d;
        end
`endif

        ws4_m2_dot u_dot_top (
            .clk(clk),
            .w_load(w_load),
            .w_in(w_in[4*c +: 4]),
            .a(a[15:0]),
            .wave0(wave0[G_TOP]),
            .wave1(wave1[G_TOP]),
            .wtog(wtog[G_TOP]),
            .rtog(rtog[G_TOP]),
            .w_out(w_mid),
            .dot_q(dot_top)
        );

        ws4_m2_dot u_dot_bot (
            .clk(clk),
            .w_load(w_load),
            .w_in(w_mid),
            .a(a[31:16]),
            .wave0(wave0[G_BOT]),
            .wave1(wave1[G_BOT]),
            .wtog(wtog[G_BOT]),
            .rtog(rtog[G_BOT]),
            .w_out(w_unused),
            .dot_q(dot_bot)
        );

        ws8_pair_add u_pair (
            .clk(clk),
            .x(dot_top),
            .y(dot_bot),
            .sum_q(dot_sum)
        );

        ws4_fast_csa_acc #(.TERM_W(11)) u_acc (
            .clk(clk),
            .valid_q(v_q),
            .clear_lo_q(clr_lo_q),
            .clear_hi_q(clr_hi_q),
            .term_q(dot_sum),
            .s_q(col_s[16*c +: 16]),
            .c_q(col_c[15*c +: 15])
        );
    end

    ws_drain_cpa #(.N_COLS(8), .COL_W(3)) u_drain (
        .clk(clk),
        .rst(rst),
        .load_slot(load_slot_q),
        .col_s(col_s),
        .col_c(col_c),
        .out_valid(out_valid),
        .out_col(out_col),
        .out_sum(out_sum)
    );
endmodule
