`timescale 1ns/1ps

// Formal checkers for ws4_fast_csa_acc, ws8_pair_add, ws4_macro_array (4x4),
// and ws8_macro_array (8x8).
module ws4_fast_csa_check (
    input  logic        clk,
    input  logic        rst,
    input  logic        valid_q,
    input  logic        clear_q,
    input  logic [10:0] term_q,
    output wire         acc_ok
);
    wire [15:0] s_q;
    wire [15:1] c_q;
    // Legal contract: clear_q implies valid_q.
    wire clr = valid_q && clear_q;
    ws4_fast_csa_acc #(.TERM_W(11)) dut (.clk, .valid_q, .clear_lo_q(clr), .clear_hi_q(clr), .term_q, .s_q, .c_q);

    logic [15:0] ref_sum;
    logic        init;
    wire [15:0] ref_next = (clr ? 16'b0 : ref_sum) + (valid_q ? {5'b0, term_q} : 16'b0);

    always_ff @(posedge clk) begin
        ref_sum <= ref_next;
        init    <= rst ? 1'b0 : (init || clr);
    end

    wire [15:0] dut_sum = s_q + {c_q, 1'b0};
    assign acc_ok = !init || (dut_sum == ref_sum);
endmodule

module ws8_pair_add_check (
    input  logic       clk,
    input  logic [9:0] x,
    input  logic [9:0] y,
    output wire        add_ok
);
    wire [10:0] sum_q;
    ws8_pair_add dut (.clk, .x, .y, .sum_q);

    logic [10:0] pipe [0:4];
    always_ff @(posedge clk) begin
        pipe[0] <= {1'b0, x} + {1'b0, y};
        for (int i = 1; i < 5; i++)
            pipe[i] <= pipe[i-1];
    end
    assign add_ok = (sum_q == pipe[4]);
endmodule

module ws4_macro_array_check #(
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
    localparam int LAT = DOT_CYCLES + 10;

    wire [15:0] a_east;
    wire        out_valid;
    wire [1:0]  out_col;
    wire [15:0] out_sum;

    ws4_macro_array #(.DOT_CYCLES(DOT_CYCLES)) dut (.*);

    logic [15:0] ref_w [0:3];
    logic [3:0]  w_loaded;
    logic [15:0] a_prev;
    logic [15:0] col_sum [0:3];
    logic        col_init;

    logic [2:0]  last_gap;
    wire         legal_last = !(in_valid && in_last) || (last_gap == 3'd0);
    logic        legal_so_far;

    logic [LAT-1:0]   exp_v;
    logic [1:0]       exp_c [0:LAT-1];
    logic [15:0]      exp_s [0:LAT-1];
    logic [LAT-1:0]   exp_init;

    logic [2:0]       q_v;
    logic [1:0]       q_col [0:2];
    logic [15:0]      q_sum [0:2];
    logic [2:0]       q_init;

    logic [9:0]  dot_ref [0:3];
    logic [15:0] next_sum [0:3];
    logic in_valid_d, in_first_d, in_last_d;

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

    wire fire_last = !rst && in_valid_d && in_last_d;
    wire sum_known = w_loaded[3] && (col_init || in_first_d);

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
            col_init <= (in_valid_d && in_first_d) ? w_loaded[3] : (col_init && !w_load);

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

    wire ok_mask = !legal_so_far;
    assign valid_ok = ok_mask || (out_valid == exp_v[LAT-1]);
    assign col_ok   = ok_mask || !out_valid || (out_col == exp_c[LAT-1]);
    assign sum_ok   = ok_mask || !out_valid || !exp_init[LAT-1] || (out_sum == exp_s[LAT-1]);
    assign east_ok  = (a_east == a_prev);
endmodule

// 8x8 control, weight-shift chaining, and column-sum checker (single symbolic column + all 8 valids/cols).
module ws8_macro_array_check #(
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
    output wire         valid_ok,
    output wire         col_ok,
    output wire         sum_ok,
    output wire         east_ok
);
    localparam int LAT = DOT_CYCLES + 15;

    wire [31:0] a_east;
    wire        out_valid;
    wire [2:0]  out_col;
    wire [15:0] out_sum;

    ws8_macro_array #(.DOT_CYCLES(DOT_CYCLES)) dut (.*);

    logic [31:0] ref_w [0:7];
    logic [7:0]  w_loaded;
    logic [31:0] a_prev;
    logic [15:0] col_sum [0:7];
    logic        col_init;

    logic [3:0]  last_gap;
    wire         legal_last = !(in_valid && in_last) || (last_gap == 4'd0);
    logic        legal_so_far;

    logic [LAT-1:0]   exp_v;
    logic [2:0]       exp_c [0:LAT-1];
    logic [15:0]      exp_s [0:LAT-1];
    logic [LAT-1:0]   exp_init;

    logic [6:0]       q_v;
    logic [2:0]       q_col [0:6];
    logic [15:0]      q_sum [0:6];
    logic [6:0]       q_init;

    logic [10:0] dot_ref [0:7];
    logic [15:0] next_sum [0:7];
    logic in_valid_d, in_first_d, in_last_d;

    always_comb begin
        for (int c = 0; c < 8; c++) begin
            dot_ref[c] =
                a_prev[3:0]   * ref_w[0][4*c +: 4] +
                a_prev[7:4]   * ref_w[1][4*c +: 4] +
                a_prev[11:8]  * ref_w[2][4*c +: 4] +
                a_prev[15:12] * ref_w[3][4*c +: 4] +
                a_prev[19:16] * ref_w[4][4*c +: 4] +
                a_prev[23:20] * ref_w[5][4*c +: 4] +
                a_prev[27:24] * ref_w[6][4*c +: 4] +
                a_prev[31:28] * ref_w[7][4*c +: 4];
            next_sum[c] = ((in_valid_d && in_first_d) ? 16'b0 : col_sum[c])
                        + (in_valid_d ? {5'b0, dot_ref[c]} : 16'b0);
        end
    end

    wire fire_last = !rst && in_valid_d && in_last_d;
    wire sum_known = w_loaded[7] && (col_init || in_first_d);

    always_ff @(posedge clk) begin
        a_prev <= a;
        if (w_load) begin
            ref_w[0] <= w_in;
            for (int r = 1; r < 8; r++)
                ref_w[r] <= ref_w[r-1];
        end
        if (rst) begin
            w_loaded     <= 8'b0;
            in_valid_d   <= 1'b0;
            in_first_d   <= 1'b0;
            in_last_d    <= 1'b0;
            last_gap     <= 4'd0;
            legal_so_far <= 1'b1;
            col_init     <= 1'b0;
            exp_v        <= '0;
            exp_init     <= '0;
            q_v          <= 7'b0;
            q_init       <= 7'b0;
        end else begin
            if (w_load)
                w_loaded <= {w_loaded[6:0], 1'b1};
            in_valid_d <= in_valid;
            in_first_d <= in_first;
            in_last_d  <= in_last;
            if (in_valid && in_last)
                last_gap <= 4'd7;
            else if (last_gap != 4'd0)
                last_gap <= last_gap - 4'd1;
            legal_so_far <= legal_so_far && legal_last;

            for (int c = 0; c < 8; c++)
                col_sum[c] <= next_sum[c];
            col_init <= (in_valid_d && in_first_d) ? w_loaded[7] : (col_init && !w_load);

            if (fire_last) begin
                exp_v[0]    <= 1'b1;
                exp_c[0]    <= 3'd0;
                exp_s[0]    <= next_sum[0];
                exp_init[0] <= sum_known;
                q_v         <= 7'b111_1111;
                for (int k = 0; k < 7; k++) begin
                    q_col[k]  <= k[2:0] + 3'd1;
                    q_sum[k]  <= next_sum[k + 1];
                    q_init[k] <= sum_known;
                end
            end else if (q_v[0]) begin
                exp_v[0]    <= 1'b1;
                exp_c[0]    <= q_col[0];
                exp_s[0]    <= q_sum[0];
                exp_init[0] <= q_init[0];
                q_v         <= {1'b0, q_v[6:1]};
                for (int k = 0; k < 6; k++) begin
                    q_col[k]  <= q_col[k + 1];
                    q_sum[k]  <= q_sum[k + 1];
                    q_init[k] <= q_init[k + 1];
                end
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

    wire ok_mask = !legal_so_far;
    assign valid_ok = ok_mask || (out_valid == exp_v[LAT-1]);
    assign col_ok   = ok_mask || !out_valid || (out_col == exp_c[LAT-1]);
    assign sum_ok   = ok_mask || !out_valid || !exp_init[LAT-1] || (out_sum == exp_s[LAT-1]);
    assign east_ok  = (a_east == a_prev);
endmodule
