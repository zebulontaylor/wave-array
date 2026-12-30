`timescale 1ns/1ps

// Self-contained 4-row x 1-col Weight-Stationary surfing dot hard macro.
// Houses stationary weight shift FFs (w_q[15:0]), local activation launch FFs
// (a_q[15:0]), the proved 2-bank P30 surfing dot region, and output capture FFs
// (dot_q[9:0]). All surfing paths stay completely inside the macro boundary.
`ifndef WS4_TOP_MAPPED
module ws4_dot_macro
`ifndef WS4_MACRO_MAPPED
#(
    parameter integer DOT_CYCLES = 2
)
`endif
(
    input  logic        clk,
    input  logic        w_load,
    input  logic [3:0]  w_in,
    input  logic [15:0] a,
    output logic [3:0]  w_out,
    output logic [9:0]  dot_q
`ifdef WS4_SURF
    , input logic       fast0,
      input logic       eval0,
      input logic       fast1,
      input logic       eval1
`endif
);
    logic [15:0] w_q;
    logic [15:0] a_q;
    wire  [15:0] w_d = w_load ? {w_q[11:0], w_in} : w_q;

`ifdef WS4_MACRO_MAPPED
    wire clk_int;
    (* keep = "true" *) sky130_fd_sc_hd__clkbuf_16 u_clkbuf (.A(clk), .X(clk_int));

    for (genvar b = 0; b < 16; b++) begin : gen_in
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_wq (.CLK(clk_int), .D(w_d[b]), .Q(w_q[b]));
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_aq (.CLK(clk_int), .D(a[b]),   .Q(a_q[b]));
    end

    wire [9:0] dot_raw;
    ws4_region region (
        .a(a_q),
        .w(w_q),
        .dot(dot_raw),
        .fast0(fast0),
        .eval0(eval0),
        .fast1(fast1),
        .eval1(eval1)
    );

    for (genvar b = 0; b < 10; b++) begin : gen_out
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_1 u_dq (.CLK(clk_int), .D(dot_raw[b]), .Q(dot_q[b]));
    end
`else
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

    logic [9:0] dot_raw;
    if (DOT_CYCLES == 1) begin : gen_d1
        assign dot_raw = comb_dot;
    end else begin : gen_dn
        logic [9:0] pipe_q [0:DOT_CYCLES-2];
        always_ff @(posedge clk) begin
            pipe_q[0] <= comb_dot;
            for (int s = 1; s < DOT_CYCLES - 1; s++)
                pipe_q[s] <= pipe_q[s-1];
        end
        assign dot_raw = pipe_q[DOT_CYCLES-2];
    end

    always_ff @(posedge clk)
        dot_q <= dot_raw;
`endif

    assign w_out = w_q[15:12];
endmodule
`endif

// Fast 16-bit 3:2 Carry-Save accumulator with pre-registered clear/valid tags.
// 3-gate depth (mask + 2 XORs / 1 MAJ3) closes < 1.15 ns in SKY130 HD TT.
module ws4_fast_csa_acc #(
    parameter integer TERM_W = 10
) (
    input  logic              clk,
    input  logic              valid_q,
    input  logic              clear_lo_q,
    input  logic              clear_hi_q,
    input  logic [TERM_W-1:0] term_q,
    output logic [15:0]       s_q,
    output logic [15:1]       c_q
);
    wire [15:0] ps   = {clear_hi_q ? 8'b0 : s_q[15:8], clear_lo_q ? 8'b0 : s_q[7:0]};
    wire [15:0] pc   = {clear_hi_q ? 8'b0 : c_q[15:8], clear_lo_q ? 8'b0 : {c_q[7:1], 1'b0}};
    wire [15:0] term = valid_q ? {{(16-TERM_W){1'b0}}, term_q} : 16'b0;

    wire [15:0] next_s = ps ^ pc ^ term;
    wire [15:1] next_c = (ps[14:0] & pc[14:0]) | (ps[14:0] & term[14:0]) | (pc[14:0] & term[14:0]);

    always_ff @(posedge clk) begin
        s_q <= next_s;
        c_q <= next_c;
    end
endmodule

// 5-stage 2-bit pipelined 10-bit adder (1 carry/stage -> < 1.05 ns).
// Reduces two vertical ws4_dot_macro outputs (0..900 each) to an 11-bit sum (0..1800).
module ws8_pair_add (
    input  logic        clk,
    input  logic [9:0]  x,
    input  logic [9:0]  y,
    output logic [10:0] sum_q
);
    wire [2:0] s0 = {1'b0, x[1:0]} + {1'b0, y[1:0]};
    logic [1:0] p1_sum; logic p1_cy; logic [7:0] p1_x, p1_y;

    wire [2:0] s1 = {1'b0, p1_x[1:0]} + {1'b0, p1_y[1:0]} + {2'b0, p1_cy};
    logic [3:0] p2_sum; logic p2_cy; logic [5:0] p2_x, p2_y;

    wire [2:0] s2 = {1'b0, p2_x[1:0]} + {1'b0, p2_y[1:0]} + {2'b0, p2_cy};
    logic [5:0] p3_sum; logic p3_cy; logic [3:0] p3_x, p3_y;

    wire [2:0] s3 = {1'b0, p3_x[1:0]} + {1'b0, p3_y[1:0]} + {2'b0, p3_cy};
    logic [7:0] p4_sum; logic p4_cy; logic [1:0] p4_x, p4_y;

    wire [2:0] s4 = {1'b0, p4_x} + {1'b0, p4_y} + {2'b0, p4_cy};

    always_ff @(posedge clk) begin
        p1_sum <= s0[1:0]; p1_cy <= s0[2]; p1_x <= x[9:2];    p1_y <= y[9:2];
        p2_sum <= {s1[1:0], p1_sum}; p2_cy <= s1[2]; p2_x <= p1_x[7:2]; p2_y <= p1_y[7:2];
        p3_sum <= {s2[1:0], p2_sum}; p3_cy <= s2[2]; p3_x <= p2_x[5:2]; p3_y <= p2_y[5:2];
        p4_sum <= {s3[1:0], p3_sum}; p4_cy <= s3[2]; p4_x <= p3_x[3:2]; p4_y <= p3_y[3:2];
        sum_q  <= {s4, p4_sum};
    end
endmodule

// Shared serial drain shift chain + 8-stage 2-bit pipelined CPA (1 carry/stage -> < 1.05 ns).
// Valid registers reset on rst; data registers have no reset so rst stays off data paths.
// Per-slot replicated load pulses keep drain_load fanout at 31 FFs.
module ws_drain_cpa #(
    parameter integer N_COLS = 4,
    parameter integer COL_W  = 2
) (
    input  logic                 clk,
    input  logic                 rst,
    input  logic [N_COLS-1:0]    load_slot,
    input  logic [16*N_COLS-1:0] col_s,
    input  logic [15*N_COLS-1:0] col_c,
    output logic                 out_valid,
    output logic [COL_W-1:0]     out_col,
    output logic [15:0]          out_sum
);
    logic [15:0]      cpa0_s;
    logic [15:1]      cpa0_c;
    logic             cpa0_v;
    logic [COL_W-1:0] cpa0_col;
    logic [15:0]      drain_s [0:N_COLS-2];
    logic [15:1]      drain_c [0:N_COLS-2];
    logic [N_COLS-2:0] drain_v;

    // Control valid chain (resets on rst).
    always_ff @(posedge clk) begin
        if (rst) begin
            cpa0_v  <= 1'b0;
            drain_v <= '0;
        end else if (load_slot[0]) begin
            cpa0_v  <= 1'b1;
            drain_v <= '1;
        end else if (drain_v[0]) begin
            cpa0_v  <= 1'b1;
            drain_v <= {1'b0, drain_v[N_COLS-2:1]};
        end else begin
            cpa0_v  <= 1'b0;
        end
    end

    // Data shift chain (no reset, unconditional shift when not loading;
    // drain_v gates cpa0_v only, eliminating high-fanout drain_v[0] from data paths).
    always_ff @(posedge clk) begin
        if (load_slot[0]) begin
            cpa0_s   <= col_s[0 +: 16];
            cpa0_c   <= col_c[0 +: 15];
            cpa0_col <= '0;
        end else begin
            cpa0_s   <= drain_s[0];
            cpa0_c   <= drain_c[0];
            cpa0_col <= cpa0_col + {{(COL_W-1){1'b0}}, 1'b1};
        end
    end

    for (genvar k = 0; k < N_COLS - 1; k++) begin : gen_slot
        always_ff @(posedge clk) begin
            if (load_slot[k + 1]) begin
                drain_s[k] <= col_s[16*(k + 1) +: 16];
                drain_c[k] <= col_c[15*(k + 1) +: 15];
            end else if (k < N_COLS - 2) begin
                drain_s[k] <= drain_s[k + 1];
                drain_c[k] <= drain_c[k + 1];
            end
        end
    end

    // 8-stage 2-bit pipelined CPA.
    logic [1:0]  cpa1_sum; logic [13:0] cpa1_s, cpa1_c; logic cpa1_cy, cpa1_v; logic [COL_W-1:0] cpa1_col;
    logic [3:0]  cpa2_sum; logic [11:0] cpa2_s, cpa2_c; logic cpa2_cy, cpa2_v; logic [COL_W-1:0] cpa2_col;
    logic [5:0]  cpa3_sum; logic [9:0]  cpa3_s, cpa3_c; logic cpa3_cy, cpa3_v; logic [COL_W-1:0] cpa3_col;
    logic [7:0]  cpa4_sum; logic [7:0]  cpa4_s, cpa4_c; logic cpa4_cy, cpa4_v; logic [COL_W-1:0] cpa4_col;
    logic [9:0]  cpa5_sum; logic [5:0]  cpa5_s, cpa5_c; logic cpa5_cy, cpa5_v; logic [COL_W-1:0] cpa5_col;
    logic [11:0] cpa6_sum; logic [3:0]  cpa6_s, cpa6_c; logic cpa6_cy, cpa6_v; logic [COL_W-1:0] cpa6_col;
    logic [13:0] cpa7_sum; logic [1:0]  cpa7_s, cpa7_c; logic cpa7_cy, cpa7_v; logic [COL_W-1:0] cpa7_col;

    wire [2:0] b0 = {1'b0, cpa0_s[1:0]} + {1'b0, cpa0_c[1], 1'b0};
    wire [2:0] b1 = {1'b0, cpa1_s[1:0]} + {1'b0, cpa1_c[1:0]} + {2'b0, cpa1_cy};
    wire [2:0] b2 = {1'b0, cpa2_s[1:0]} + {1'b0, cpa2_c[1:0]} + {2'b0, cpa2_cy};
    wire [2:0] b3 = {1'b0, cpa3_s[1:0]} + {1'b0, cpa3_c[1:0]} + {2'b0, cpa3_cy};
    wire [2:0] b4 = {1'b0, cpa4_s[1:0]} + {1'b0, cpa4_c[1:0]} + {2'b0, cpa4_cy};
    wire [2:0] b5 = {1'b0, cpa5_s[1:0]} + {1'b0, cpa5_c[1:0]} + {2'b0, cpa5_cy};
    wire [2:0] b6 = {1'b0, cpa6_s[1:0]} + {1'b0, cpa6_c[1:0]} + {2'b0, cpa6_cy};
    wire [1:0] b7 = cpa7_s + cpa7_c + {1'b0, cpa7_cy};

    always_ff @(posedge clk) begin
        if (rst) begin
            cpa1_v <= 1'b0; cpa2_v <= 1'b0; cpa3_v <= 1'b0; cpa4_v <= 1'b0;
            cpa5_v <= 1'b0; cpa6_v <= 1'b0; cpa7_v <= 1'b0; out_valid <= 1'b0;
        end else begin
            cpa1_v <= cpa0_v; cpa2_v <= cpa1_v; cpa3_v <= cpa2_v; cpa4_v <= cpa3_v;
            cpa5_v <= cpa4_v; cpa6_v <= cpa5_v; cpa7_v <= cpa6_v; out_valid <= cpa7_v;
        end
    end

    always_ff @(posedge clk) begin
        cpa1_col <= cpa0_col; cpa1_sum <= b0[1:0];           cpa1_cy <= b0[2]; cpa1_s <= cpa0_s[15:2]; cpa1_c <= cpa0_c[15:2];
        cpa2_col <= cpa1_col; cpa2_sum <= {b1[1:0], cpa1_sum}; cpa2_cy <= b1[2]; cpa2_s <= cpa1_s[13:2]; cpa2_c <= cpa1_c[13:2];
        cpa3_col <= cpa2_col; cpa3_sum <= {b2[1:0], cpa2_sum}; cpa3_cy <= b2[2]; cpa3_s <= cpa2_s[11:2]; cpa3_c <= cpa2_c[11:2];
        cpa4_col <= cpa3_col; cpa4_sum <= {b3[1:0], cpa3_sum}; cpa4_cy <= b3[2]; cpa4_s <= cpa3_s[9:2];  cpa4_c <= cpa3_c[9:2];
        cpa5_col <= cpa4_col; cpa5_sum <= {b4[1:0], cpa4_sum}; cpa5_cy <= b4[2]; cpa5_s <= cpa4_s[7:2];  cpa5_c <= cpa4_c[7:2];
        cpa6_col <= cpa5_col; cpa6_sum <= {b5[1:0], cpa5_sum}; cpa6_cy <= b5[2]; cpa6_s <= cpa5_s[5:2];  cpa6_c <= cpa5_c[5:2];
        cpa7_col <= cpa6_col; cpa7_sum <= {b6[1:0], cpa6_sum}; cpa7_cy <= b6[2]; cpa7_s <= cpa6_s[3:2];  cpa7_c <= cpa6_c[3:2];
        out_col  <= cpa7_col; out_sum  <= {b7, cpa7_sum};
    end
endmodule

// 4x4 Weight-Stationary macro-tile (16 MACs/cycle = 4 ws4_dot_macro instances).
// LAT = DOT_CYCLES + 9 cycles (col 0..3 drain sequentially, zero-bubble for L >= 4).
module ws4_macro_array #(
    parameter integer DOT_CYCLES = 2
) (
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
`ifdef WS4_SURF
    , input logic [3:0] fast0,
      input logic [3:0] eval0,
      input logic [3:0] fast1,
      input logic [3:0] eval1
`endif
);
    logic [15:0] a_east_q;
    always_ff @(posedge clk)
        a_east_q <= a;
    assign a_east = a_east_q;

    // Control tags aligned with dot_q at edge DOT_CYCLES.
    // load_slot_q fires 1 cycle later so drain taps registered CSA s_q/c_q (breaks CSA->drain path).
    logic [2:0] tags_q [0:DOT_CYCLES-1];
    logic       last_q;
    logic [3:0] load_slot_q;
    wire        last_fire = !rst && tags_q[DOT_CYCLES-1][2] && tags_q[DOT_CYCLES-1][0];
    wire        v_d   = rst ? 1'b0 : tags_q[DOT_CYCLES-1][2];
    wire        clr_d = rst ? 1'b0 : (tags_q[DOT_CYCLES-1][2] && tags_q[DOT_CYCLES-1][1]);

    always_ff @(posedge clk) begin
        if (rst) begin
            for (int i = 0; i < DOT_CYCLES; i++)
                tags_q[i] <= 3'b0;
            last_q <= 1'b0;
        end else begin
            tags_q[0] <= {in_valid, in_first, in_last};
            for (int i = 1; i < DOT_CYCLES; i++)
                tags_q[i] <= tags_q[i-1];
            last_q <= last_fire;
        end
    end

    // Replicate load_slot FFs explicitly so each drives at most 31 drain FFs.
    wire load_d = !rst && last_q;
`ifdef WS4_TOP_MAPPED
    for (genvar k = 0; k < 4; k++) begin : gen_ld
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_ld (.CLK(clk), .D(load_d), .Q(load_slot_q[k]));
    end
`else
    always_ff @(posedge clk)
        load_slot_q <= {4{load_d}};
`endif

    wire [63:0] col_s;
    wire [59:0] col_c;

    for (genvar c = 0; c < 4; c++) begin : gen_col
        wire [3:0] w_unused;
        wire [9:0] dot_q;
        logic      v_q, clr_lo_q, clr_hi_q;

`ifdef WS4_TOP_MAPPED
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

        ws4_dot_macro
`ifndef WS4_MACRO_MAPPED
            #(.DOT_CYCLES(DOT_CYCLES))
`endif
            u_dot (
                .clk(clk),
                .w_load(w_load),
                .w_in(w_in[4*c +: 4]),
                .a(a),
                .w_out(w_unused),
                .dot_q(dot_q)
`ifdef WS4_SURF
                , .fast0(fast0[c]),
                  .eval0(eval0[c]),
                  .fast1(fast1[c]),
                  .eval1(eval1[c])
`endif
            );

        ws4_fast_csa_acc #(.TERM_W(10)) u_acc (
            .clk(clk),
            .valid_q(v_q),
            .clear_lo_q(clr_lo_q),
            .clear_hi_q(clr_hi_q),
            .term_q(dot_q),
            .s_q(col_s[16*c +: 16]),
            .c_q(col_c[15*c +: 15])
        );
    end

    ws_drain_cpa #(.N_COLS(4), .COL_W(2)) u_drain (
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

// 8x8 Weight-Stationary macro array (64 MACs/cycle = 2x8 = 16 ws4_dot_macro instances).
// Weights shift south across 2 stacked macros per column (8 cycles of w_load).
// Each column sums its top & bottom dot_q via a 5-stage 2-bit adder into a 16-bit CSA.
// LAT = DOT_CYCLES + 14 cycles (col 0..7 drain sequentially, zero-bubble for L >= 8).
module ws8_macro_array #(
    parameter integer DOT_CYCLES = 2
) (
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
`ifdef WS4_SURF
    , input logic [15:0] fast0,
      input logic [15:0] eval0,
      input logic [15:0] fast1,
      input logic [15:0] eval1
`endif
);
    localparam integer TAG_DEPTH = DOT_CYCLES + 5; // +5 cycles for ws8_pair_add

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
`ifdef WS4_TOP_MAPPED
    for (genvar k = 0; k < 8; k++) begin : gen_ld
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_ld (.CLK(clk), .D(load_d), .Q(load_slot_q[k]));
    end
`else
    always_ff @(posedge clk)
        load_slot_q <= {8{load_d}};
`endif

    wire [127:0] col_s;
    wire [119:0] col_c;

    for (genvar c = 0; c < 8; c++) begin : gen_col
        wire [3:0]  w_mid, w_unused;
        wire [9:0]  dot_top, dot_bot;
        wire [10:0] dot_sum;
        logic       v_q, clr_lo_q, clr_hi_q;

`ifdef WS4_TOP_MAPPED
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

        ws4_dot_macro
`ifndef WS4_MACRO_MAPPED
            #(.DOT_CYCLES(DOT_CYCLES))
`endif
            u_dot_top (
                .clk(clk),
                .w_load(w_load),
                .w_in(w_in[4*c +: 4]),
                .a(a[15:0]),
                .w_out(w_mid),
                .dot_q(dot_top)
`ifdef WS4_SURF
                , .fast0(fast0[c]),
                  .eval0(eval0[c]),
                  .fast1(fast1[c]),
                  .eval1(eval1[c])
`endif
            );

        ws4_dot_macro
`ifndef WS4_MACRO_MAPPED
            #(.DOT_CYCLES(DOT_CYCLES))
`endif
            u_dot_bot (
                .clk(clk),
                .w_load(w_load),
                .w_in(w_mid),
                .a(a[31:16]),
                .w_out(w_unused),
                .dot_q(dot_bot)
`ifdef WS4_SURF
                , .fast0(fast0[8 + c]),
                  .eval0(eval0[8 + c]),
                  .fast1(fast1[8 + c]),
                  .eval1(eval1[8 + c])
`endif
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
