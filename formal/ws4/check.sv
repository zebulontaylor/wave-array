`timescale 1ns/1ps

// Formal checker for ws4_csa_acc and full ws4_array (weight load, dot products,
// CSA recurrence, bubbles, reset, and 4-cycle serial drain through the shared CPA).
module ws4_csa_check (
    input  logic       clk,
    input  logic       rst,
    input  logic       valid,
    input  logic       first,
    input  logic [9:0] dot_q,
    output wire        acc_ok
);
    wire [15:0] next_s;
    wire [15:1] next_c;
    ws4_csa_acc dut (.clk, .valid, .first, .dot_q, .next_s, .next_c);

    logic [15:0] ref_sum;
    logic        init;
    wire [15:0] ref_next = ((valid && first) ? 16'b0 : ref_sum) + (valid ? {6'b0, dot_q} : 16'b0);

    always_ff @(posedge clk) begin
        ref_sum <= ref_next;
        init    <= rst ? 1'b0 : (init || (valid && first));
    end

    wire [15:0] dut_sum = next_s + {next_c, 1'b0};
    assign acc_ok = !(init || (valid && first)) || (dut_sum == ref_next);
endmodule

module ws4_array_check #(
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
    output wire         valid_ok,
    output wire         col_ok,
    output wire         sum_ok,
    output wire         east_ok
);
    localparam int LAT = DOT_CYCLES + 5;

    wire [15:0] a_east;
    wire        out_valid;
    wire [1:0]  out_col;
    wire [15:0] out_sum;

    ws4_array #(.DOT_CYCLES(DOT_CYCLES)) dut (.*);

    // The dot uses the activation from the previous edge and the current weights.
    logic [15:0] ref_w [0:3];
    logic [3:0]  w_loaded;
    logic [15:0] a_prev;
    logic        in_valid_d, in_first_d, in_last_d;
    logic [15:0] col_sum [0:3];
    logic        col_init;

    // Track launches separated by >= 4 cycles between consecutive in_last assertions.
    logic [2:0]  last_gap;
    wire         legal_last = !(in_valid && in_last) || (last_gap == 3'd0);
    logic        legal_so_far;

    // Output scoreboard shifted by LAT cycles.
    logic [LAT-1:0]   exp_v;
    logic [1:0]       exp_c [0:LAT-1];
    logic [15:0]      exp_s [0:LAT-1];
    logic [LAT-1:0]   exp_init;

    // Drain queue matching the 4-cycle serial drain (col 0..3).
    logic [2:0]       q_v;
    logic [1:0]       q_col [0:2];
    logic [15:0]      q_sum [0:2];
    logic [2:0]       q_init;

    logic [9:0]  dot_ref [0:3];
    logic [15:0] next_sum [0:3];
    always_comb begin
        for (int c = 0; c < 4; c++) begin
            dot_ref[c] =
                a_prev[3:0]   * ref_w[0][4*c +: 4] +
                a_prev[7:4]   * ref_w[1][4*c +: 4] +
                a_prev[11:8]  * ref_w[2][4*c +: 4] +
                a_prev[15:12] * ref_w[3][4*c +: 4];
            next_sum[c] = ((in_valid_d && in_first_d) ? 16'b0 : col_sum[c])
                        + (in_valid_d ? {6'b0, dot_ref[c]} : 16'b0);
        end
    end

    wire  fire_last = !rst && in_valid_d && in_last_d;
    // Once initialized, shifting in new weights keeps every operand known.
    wire  sum_known = w_loaded[3] && (col_init || (in_valid_d && in_first_d));

    always_ff @(posedge clk) begin
        a_prev <= a;
        if (w_load) begin
            ref_w[0] <= w_in;
            for (int r = 1; r < 4; r++)
                ref_w[r] <= ref_w[r-1];
        end

        if (rst) begin
            w_loaded     <= 4'b0;
            in_valid_d   <= 1'b0;
            in_first_d   <= 1'b0;
            in_last_d    <= 1'b0;
            last_gap     <= 3'd0;
            legal_so_far <= 1'b1;
            col_init     <= 1'b0;
            exp_v        <= '0;
            exp_init     <= '0;
            q_v          <= 3'b0;
            q_init       <= 3'b0;
        end else begin
            if (w_load)
                w_loaded <= {w_loaded[2:0], 1'b1};
            in_valid_d <= in_valid;
            in_first_d <= in_first;
            in_last_d  <= in_last;
            if (in_valid && in_last)
                last_gap <= 3'd3;
            else if (last_gap != 3'd0)
                last_gap <= last_gap - 3'd1;
            legal_so_far <= legal_so_far && legal_last;

            for (int c = 0; c < 4; c++)
                col_sum[c] <= next_sum[c];
            col_init <= sum_known;

            // Feed pipeline of expected outputs (aligned to LAT from launch).
            if (fire_last) begin
                exp_v[0]    <= 1'b1;
                exp_c[0]    <= 2'd0;
                exp_s[0]    <= next_sum[0];
                exp_init[0] <= sum_known;
                q_v         <= 3'b111;
                q_col[0]    <= 2'd1; q_sum[0] <= next_sum[1]; q_init[0] <= sum_known;
                q_col[1]    <= 2'd2; q_sum[1] <= next_sum[2]; q_init[1] <= sum_known;
                q_col[2]    <= 2'd3; q_sum[2] <= next_sum[3]; q_init[2] <= sum_known;
            end else if (q_v[0]) begin
                exp_v[0]    <= 1'b1;
                exp_c[0]    <= q_col[0];
                exp_s[0]    <= q_sum[0];
                exp_init[0] <= q_init[0];
                q_v         <= {1'b0, q_v[2:1]};
                q_col[0]    <= q_col[1]; q_sum[0] <= q_sum[1]; q_init[0] <= q_init[1];
                q_col[1]    <= q_col[2]; q_sum[1] <= q_sum[2]; q_init[1] <= q_init[2];
            end else begin
                exp_v[0]    <= 1'b0;
                exp_init[0] <= 1'b0;
            end

            for (int i = 1; i < LAT; i++) begin
                exp_v[i]    <= exp_v[i-1];
                exp_c[i]    <= exp_c[i-1];
                exp_s[i]    <= exp_s[i-1];
                exp_init[i] <= exp_init[i-1];
            end
        end
    end

    // A last launch at edge n enters exp_v[0] at n+1. The DUT loads cpa0
    // at n+DOT_CYCLES+1 and emits column 0 four edges later.
    wire ok_mask = !legal_so_far;
    assign valid_ok = ok_mask || (out_valid == exp_v[LAT-1]);
    assign col_ok   = ok_mask || !out_valid || (out_col == exp_c[LAT-1]);
    assign sum_ok   = ok_mask || !out_valid || !exp_init[LAT-1] || (out_sum == exp_s[LAT-1]);
    assign east_ok  = (a_east == a_prev);
endmodule
