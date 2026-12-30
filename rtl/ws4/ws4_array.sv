`timescale 1ns/1ps

// Combinational 4-way unsigned 4-bit dot product (exact P30 arithmetic).
module ws4_dot (
    input  logic [15:0] a,
    input  logic [15:0] w,
    output logic [9:0]  dot
);
    logic [7:0] p [0:3];
    for (genvar r = 0; r < 4; r++) begin : gen_mul
        assign p[r] = a[4*r +: 4] * w[4*r +: 4];
    end
    wire [8:0] lo = {1'b0, p[0]} + {1'b0, p[1]};
    wire [8:0] hi = {1'b0, p[2]} + {1'b0, p[3]};
    assign dot = {1'b0, lo} + {1'b0, hi};
endmodule

// 16-bit 3:2 Carry-Save accumulator. Preserves (s + c) mod 2^16 even on bubbles.
module ws4_csa_acc (
    input  logic        clk,
    input  logic        valid,
    input  logic        first,
    input  logic [9:0]  dot_q,
    output logic [15:0] next_s,
    output logic [15:1] next_c
);
    logic [15:0] s_q;
    logic [15:1] c_q;

    wire clear = valid && first;
    wire [15:0] ps   = clear ? 16'b0 : s_q;
    wire [15:0] pc   = clear ? 16'b0 : {c_q, 1'b0};
    wire [15:0] term = valid ? {6'b0, dot_q} : 16'b0;

    assign next_s = ps ^ pc ^ term;
    assign next_c = (ps[14:0] & pc[14:0]) | (ps[14:0] & term[14:0]) | (pc[14:0] & term[14:0]);

    always_ff @(posedge clk) begin
        s_q <= next_s;
        c_q <= next_c;
    end
endmodule

// 4x4 Weight-Stationary macro-tile (16 MACs/cycle = 4 columns x 4-way dot).
// Weights shift south across the 4 rows when w_load is high and stay stationary
// during compute. Four column-bottom 3:2 CSA accumulators feed one shared
// 4-stage 4-bit drain CPA (zero-bubble back-to-back matrices for L >= 4).
module ws4_array #(
    parameter integer DOT_CYCLES = 2,
    // Zero selects the scheduled dot. A group size of 1, 2 or 4 fixes its own latency.
    parameter integer PE_GROUP = 0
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
    localparam integer DEPTH = PE_GROUP == 0 ? DOT_CYCLES : 2 * (4 / PE_GROUP) - 1;
    localparam bit MESH = PE_GROUP != 0;
    if (MESH && PE_GROUP != 1 && PE_GROUP != 2 && PE_GROUP != 4)
        initial $fatal(1, "PE_GROUP must be 0, 1, 2 or 4");

    wire [39:0] mesh_dots;
    if (MESH) begin : gen_mesh
        ws4_mesh #(.GROUP(PE_GROUP)) mesh (.clk, .a, .w_in, .w_load, .dots(mesh_dots));
    end

    // The full-width dots share four stationary rows. The mesh shifts weights locally.
    logic [15:0] w_row0, w_row1, w_row2, w_row3;
    wire  [15:0] w_d0 = w_load ? w_in   : w_row0;
    wire  [15:0] w_d1 = w_load ? w_row0 : w_row1;
    wire  [15:0] w_d2 = w_load ? w_row1 : w_row2;
    wire  [15:0] w_d3 = w_load ? w_row2 : w_row3;
`ifdef WS4_MAPPED
    for (genvar b = 0; b < 16; b++) begin : gen_w
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_w0 (.CLK(clk), .D(w_d0[b]), .Q(w_row0[b]));
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_w1 (.CLK(clk), .D(w_d1[b]), .Q(w_row1[b]));
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_w2 (.CLK(clk), .D(w_d2[b]), .Q(w_row2[b]));
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_w3 (.CLK(clk), .D(w_d3[b]), .Q(w_row3[b]));
    end
`else
    always_ff @(posedge clk) begin
        w_row0 <= w_d0;
        w_row1 <= w_d1;
        w_row2 <= w_d2;
        w_row3 <= w_d3;
    end
`endif

    // Dedicated east-forwarding activation register (kept separate from column launches).
    logic [15:0] a_east_q;
`ifdef WS4_MAPPED
    for (genvar b = 0; b < 16; b++) begin : gen_ae
        (* keep = "true" *) sky130_fd_sc_hd__dfxtp_1 u_ae (.CLK(clk), .D(a[b]), .Q(a_east_q[b]));
    end
`else
    always_ff @(posedge clk)
        a_east_q <= a;
`endif
    assign a_east = a_east_q;

    // Control tags {valid, first, last} aligned with dot_q capture at DEPTH.
    logic [2:0] tags_q [0:DEPTH-1];
    logic       drain_load_q;
    always_ff @(posedge clk) begin
        if (rst) begin
            for (int i = 0; i < DEPTH; i++)
                tags_q[i] <= 3'b0;
            drain_load_q <= 1'b0;
        end else begin
            tags_q[0] <= {in_valid, in_first, in_last};
            for (int i = 1; i < DEPTH; i++)
                tags_q[i] <= tags_q[i-1];
            drain_load_q <= tags_q[DEPTH-1][2] && tags_q[DEPTH-1][0];
        end
    end
    wire [1:0] vf_d = rst ? 2'b0 : tags_q[DEPTH-1][2:1];

    wire [15:0] next_s [0:3];
    wire [15:1] next_c [0:3];

    for (genvar c = 0; c < 4; c++) begin : gen_col
        // Per-column local dfxtp_2 launch and {valid, first} tag registers keep fanout low.
        logic [15:0] a_q;
        logic [1:0]  vf_q;
`ifdef WS4_MAPPED
        for (genvar b = 0; b < 16; b++) begin : gen_aq
            (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_aq (.CLK(clk), .D(a[b]), .Q(a_q[b]));
        end
        for (genvar b = 0; b < 2; b++) begin : gen_tq
            (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_tq (.CLK(clk), .D(vf_d[b]), .Q(vf_q[b]));
        end
`else
        always_ff @(posedge clk) begin
            a_q  <= a;
            vf_q <= vf_d;
        end
`endif

        wire [15:0] w_col = {
            w_row3[4*c +: 4],
            w_row2[4*c +: 4],
            w_row1[4*c +: 4],
            w_row0[4*c +: 4]
        };
        logic [9:0] dot_raw, dot_q;

`ifdef WS4_MAPPED
        ws4_region region (
            .a(a_q),
            .w(w_col),
            .dot(dot_raw),
`ifdef WS4_SURF
            .fast0(fast0[c]),
            .eval0(eval0[c]),
            .fast1(fast1[c]),
            .eval1(eval1[c])
`else
            .clk(clk)
`endif
        );
`else
        if (MESH) begin : gen_grouped
            assign dot_raw = mesh_dots[10*c +: 10];
        end else begin : gen_dot
            wire [9:0] comb_dot;
            ws4_dot dot_inst (.a(a_q), .w(w_col), .dot(comb_dot));
            if (DEPTH == 1) begin : gen_d1
                assign dot_raw = comb_dot;
            end else begin : gen_dn
                logic [9:0] pipe_q [0:DEPTH-2];
                always_ff @(posedge clk) begin
                    pipe_q[0] <= comb_dot;
                    for (int s = 1; s < DEPTH - 1; s++)
                        pipe_q[s] <= pipe_q[s-1];
                end
                assign dot_raw = pipe_q[DEPTH-2];
            end
        end
`endif

        always_ff @(posedge clk)
            dot_q <= dot_raw;

        ws4_csa_acc acc (
            .clk(clk),
            .valid(vf_q[1]),
            .first(vf_q[0]),
            .dot_q(dot_q),
            .next_s(next_s[c]),
            .next_c(next_c[c])
        );
    end

    // Shared 3-slot drain shift chain + 4-stage 4-bit CPA (one for all 4 columns).
    logic [15:0] cpa0_s;
    logic [15:1] cpa0_c;
    logic        cpa0_v;
    logic [1:0]  cpa0_col;
    logic [15:0] drain_s [0:2];
    logic [15:1] drain_c [0:2];
    logic [2:0]  drain_v;

    always_ff @(posedge clk) begin
        if (rst) begin
            // The mapped increment/hold logic feeds both column bits back.
            // Start it from a known value before the first drain.
            cpa0_col <= 2'b0;
            cpa0_v   <= 1'b0;
            drain_v  <= 3'b0;
        end else if (drain_load_q) begin
            cpa0_s     <= next_s[0];
            cpa0_c     <= next_c[0];
            cpa0_v     <= 1'b1;
            cpa0_col   <= 2'd0;
            drain_s[0] <= next_s[1];
            drain_c[0] <= next_c[1];
            drain_s[1] <= next_s[2];
            drain_c[1] <= next_c[2];
            drain_s[2] <= next_s[3];
            drain_c[2] <= next_c[3];
            drain_v    <= 3'b111;
        end else if (drain_v[0]) begin
            cpa0_s     <= drain_s[0];
            cpa0_c     <= drain_c[0];
            cpa0_v     <= 1'b1;
            cpa0_col   <= cpa0_col + 2'd1;
            drain_s[0] <= drain_s[1];
            drain_c[0] <= drain_c[1];
            drain_s[1] <= drain_s[2];
            drain_c[1] <= drain_c[2];
            drain_v    <= {1'b0, drain_v[2:1]};
        end else begin
            cpa0_v     <= 1'b0;
        end
    end

    // 4-stage 4-bit pipelined shared drain CPA (3 carries/stage -> <1.3 ns).
    logic [3:0]  cpa1_sum;
    logic [11:0] cpa1_s, cpa1_c;
    logic        cpa1_cy, cpa1_v;
    logic [1:0]  cpa1_col;

    logic [7:0]  cpa2_sum;
    logic [7:0]  cpa2_s, cpa2_c;
    logic        cpa2_cy, cpa2_v;
    logic [1:0]  cpa2_col;

    logic [11:0] cpa3_sum;
    logic [3:0]  cpa3_s, cpa3_c;
    logic        cpa3_cy, cpa3_v;
    logic [1:0]  cpa3_col;

    wire [4:0] nib0 = {1'b0, cpa0_s[3:0]} + {1'b0, cpa0_c[3:1], 1'b0};
    wire [4:0] nib1 = {1'b0, cpa1_s[3:0]} + {1'b0, cpa1_c[3:0]} + {4'b0, cpa1_cy};
    wire [4:0] nib2 = {1'b0, cpa2_s[3:0]} + {1'b0, cpa2_c[3:0]} + {4'b0, cpa2_cy};
    wire [3:0] nib3 = cpa3_s + cpa3_c + {3'b0, cpa3_cy};

    always_ff @(posedge clk) begin
        if (rst) begin
            cpa1_v    <= 1'b0;
            cpa2_v    <= 1'b0;
            cpa3_v    <= 1'b0;
            out_valid <= 1'b0;
        end else begin
            cpa1_v   <= cpa0_v;
            cpa1_col <= cpa0_col;
            cpa1_sum <= nib0[3:0];
            cpa1_cy  <= nib0[4];
            cpa1_s   <= cpa0_s[15:4];
            cpa1_c   <= cpa0_c[15:4];

            cpa2_v   <= cpa1_v;
            cpa2_col <= cpa1_col;
            cpa2_sum <= {nib1[3:0], cpa1_sum};
            cpa2_cy  <= nib1[4];
            cpa2_s   <= cpa1_s[11:4];
            cpa2_c   <= cpa1_c[11:4];

            cpa3_v   <= cpa2_v;
            cpa3_col <= cpa2_col;
            cpa3_sum <= {nib2[3:0], cpa2_sum};
            cpa3_cy  <= nib2[4];
            cpa3_s   <= cpa2_s[7:4];
            cpa3_c   <= cpa2_c[7:4];

            out_valid <= cpa3_v;
            out_col   <= cpa3_col;
            out_sum   <= {nib3, cpa3_sum};
        end
    end
endmodule

// Each group spans GROUP rows and columns. Activations cross one register
// per group to the east and partial sums cross one per group to the south.
// The array supplies the final dot capture and the shared accumulator.
module ws4_mesh #(
    parameter integer GROUP = 1
) (
    input  logic        clk,
    input  logic [15:0] a,
    input  logic [15:0] w_in,
    input  logic        w_load,
    output wire  [39:0] dots
);
    localparam integer N = 4 / GROUP;
    // Group (i,j) consumes launch k just after edge k+i+j. Row i enters
    // i clocks late, then each eastward hop adds one clock.
    logic [15:0] act [0:2*N-2];
    logic [15:0] weights [0:N-1];
    logic        load [0:2*N-2];
    assign weights[0] = w_in;
    assign load[0] = w_load;
    always_ff @(posedge clk) begin
        act[0] <= a;
        for (int t = 1; t < 2*N-1; t++) begin
            act[t] <= act[t-1];
            load[t] <= load[t-1];
        end
        for (int t = 1; t < N; t++)
            weights[t] <= weights[t-1];
    end

    for (genvar c = 0; c < 4; c++) begin : gen_column
        localparam integer J = c / GROUP;
        logic [3:0] w [0:3];
        wire [9:0] sum [0:4];
        assign sum[0] = 0;
        for (genvar r = 0; r < 4; r++) begin : gen_row
            localparam integer AGE = r / GROUP + J;
            logic [3:0] w_src;
            logic [9:0] north;
            if (r == 0) begin : gen_top
                assign w_src = weights[J][4*c +: 4];
                assign north = sum[r];
            end else if (r % GROUP == 0) begin : gen_edge
                // The next group loads one cycle later. Preserve the outgoing
                // weight even when a second load follows immediately.
                always_ff @(posedge clk) begin
                    w_src <= w[r-1];
                    north <= sum[r];
                end
            end else begin : gen_inside
                assign w_src = w[r-1];
                assign north = sum[r];
            end
            always_ff @(posedge clk)
                if (load[AGE]) w[r] <= w_src;

            wire [7:0] product = act[AGE][4*r +: 4] * w[r];
            assign sum[r+1] = north + {2'b0, product};
        end

        // Align early columns with the rightmost one before accumulation.
        logic [9:0] aligned [0:N-1-J];
        assign aligned[0] = sum[4];
        for (genvar t = 1; t < N-J; t++) begin : gen_align
            always_ff @(posedge clk)
                aligned[t] <= aligned[t-1];
        end
        assign dots[10*c +: 10] = aligned[N-1-J];
    end
endmodule
