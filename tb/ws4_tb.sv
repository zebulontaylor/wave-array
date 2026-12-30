`timescale 1ps/1ps

module ws4_tb;
    localparam int DOT_CYCLES = `ifdef WS4_DOT_CYCLES `WS4_DOT_CYCLES `else 2 `endif;
    localparam int PE_GROUP = `ifdef WS4_PE_GROUP `WS4_PE_GROUP `else 0 `endif;
    localparam int LAT = DOT_CYCLES + 5;
    localparam int MATRICES = 1000;

    logic        clk = 0;
    logic        rst, w_load, in_valid, in_first, in_last;
    logic [15:0] w_in, a;
    logic [15:0] a_east;
    logic        out_valid;
    logic [1:0]  out_col;
    logic [15:0] out_sum;

`ifdef WS4_SURF
    logic [3:0] fast0 = 0, eval0 = 0;
    always @(posedge clk) begin
        fast0 <= #1600 '1;
        fast0 <= #3100 '0;
        eval0 <= #1700 '1;
        eval0 <= #1900 '0;
    end
`endif

    ws4_array #(.DOT_CYCLES(DOT_CYCLES), .PE_GROUP(PE_GROUP)) dut (
        .clk, .rst, .w_load, .w_in,
        .in_valid, .in_first, .in_last, .a,
        .a_east, .out_valid, .out_col, .out_sum
`ifdef WS4_SURF
        , .fast0, .eval0
`endif
    );

    int cycle = 0, outputs_checked = 0;
    logic [15:0] ref_w [0:3];
    logic [15:0] col_acc [0:3];
    logic [LAT:0]  due_v = '0;
    logic [1:0]    due_col [0:LAT];
    logic [15:0]   due_sum [0:LAT];
    logic [2:0]    q_v = 3'b0;
    logic [1:0]    q_col [0:2];
    logic [15:0]   q_sum [0:2];

    task automatic step(
        input logic [15:0] act,
        input logic        valid, first, last,
        input logic        load_w = 0,
        input logic [15:0] w_row_in = 16'b0,
        input logic        reset = 0
    );
        logic [15:0] next_acc [0:3];
        logic [9:0]  d;
        a        = act;
        in_valid = valid;
        in_first = first;
        in_last  = last;
        w_load   = load_w;
        w_in     = w_row_in;
        rst      = reset;

        #1000 clk = 1;
        // Update reference model on the rising edge (matching DUT register semantics).
        if (load_w) begin
            ref_w[3] = ref_w[2];
            ref_w[2] = ref_w[1];
            ref_w[1] = ref_w[0];
            ref_w[0] = w_row_in;
        end
        if (reset) begin
            due_v = '0;
            q_v   = 3'b0;
        end else begin
            for (int c = 0; c < 4; c++) begin
                d = act[3:0]   * ref_w[0][4*c +: 4]
                  + act[7:4]   * ref_w[1][4*c +: 4]
                  + act[11:8]  * ref_w[2][4*c +: 4]
                  + act[15:12] * ref_w[3][4*c +: 4];
                next_acc[c] = ((valid && first) ? 16'b0 : col_acc[c]) + (valid ? {6'b0, d} : 16'b0);
                col_acc[c]  = next_acc[c];
            end
            for (int i = LAT; i > 0; i--) begin
                due_v[i]   = due_v[i-1];
                due_col[i] = due_col[i-1];
                due_sum[i] = due_sum[i-1];
            end
            if (valid && last) begin
                due_v[0]   = 1'b1; due_col[0] = 2'd0; due_sum[0] = next_acc[0];
                q_v        = 3'b111;
                q_col[0]   = 2'd1; q_sum[0] = next_acc[1];
                q_col[1]   = 2'd2; q_sum[1] = next_acc[2];
                q_col[2]   = 2'd3; q_sum[2] = next_acc[3];
            end else if (q_v[0]) begin
                due_v[0]   = 1'b1; due_col[0] = q_col[0]; due_sum[0] = q_sum[0];
                q_v        = {1'b0, q_v[2:1]};
                q_col[0]   = q_col[1]; q_sum[0] = q_sum[1];
                q_col[1]   = q_col[2]; q_sum[1] = q_sum[2];
            end else begin
                due_v[0]   = 1'b0;
            end
        end

        #1000 clk = 0;
        if (a_east !== act)
            $fatal(1, "cycle %0d: a_east=%h expected=%h", cycle, a_east, act);
        if (out_valid !== due_v[LAT])
            $fatal(1, "cycle %0d: out_valid=%b expected=%b", cycle, out_valid, due_v[LAT]);
        if (out_valid && (out_col !== due_col[LAT] || out_sum !== due_sum[LAT]))
            $fatal(1, "cycle %0d: col=%0d sum=%h expected col=%0d sum=%h",
                   cycle, out_col, out_sum, due_col[LAT], due_sum[LAT]);
        if (out_valid)
            outputs_checked++;
        cycle++;
    endtask

    initial begin
        logic [31:0] state = 32'h9e37_79b9;
        int len;
        step(0, 0, 0, 0, 0, 0, 1);
        // Load all-max 4x4 weights (15 everywhere) and test overflow & bubbles.
        for (int r = 0; r < 4; r++)
            step(0, 0, 0, 0, 1, 16'hffff);
        for (int k = 0; k < 80; k++) begin
            if (k == 5 || k == 40)
                step(16'hffff, 0, 1, 1); // bubble with bogus first/last
            step(16'hffff, 1, k == 0, k == 79);
        end
        // Check all four wrapped sums (80 * 900 mod 65536) before resetting.
        repeat (LAT + 3) step(0, 0, 0, 0);

        // Reset with the last launch still in flight.
        for (int k = 0; k < 6; k++)
            step(16'ha5a5, 1, k == 0, k == 5);
        step(0, 0, 0, 0, 0, 0, 1);

        // 1000 back-to-back random matrices with periodic weight reloads and varying L >= 4.
        for (int m = 0; m < MATRICES; m++) begin
            if (m % 50 == 0) begin
                // Drain active matrix before reloading stationary weights.
                repeat (LAT + 4) step(0, 0, 0, 0);
                for (int r = 0; r < 4; r++) begin
                    state ^= state << 13; state ^= state >> 17; state ^= state << 5;
                    step(0, 0, 0, 0, 1, state[15:0]);
                end
            end
            state ^= state << 13; state ^= state >> 17; state ^= state << 5;
            len = 4 + int'(state[3:0]); // L in [4, 19] (K in [16, 76])
            for (int k = 0; k < len; k++) begin
                state ^= state << 13; state ^= state >> 17; state ^= state << 5;
                // Shift one weight row with each of the first four activations.
                step(state[15:0], 1, k == 0, k == len - 1, m % 50 == 25 && k < 4, state[31:16]);
            end
        end
        repeat (LAT + 5) step(0, 0, 0, 0);
        if (outputs_checked != 4 * (MATRICES + 1))
            $fatal(1, "checked %0d outputs, expected %0d", outputs_checked, 4 * (MATRICES + 1));
        $display("PASS ws4_tb cycles=%0d outputs=%0d", cycle, outputs_checked);
        $finish;
    end
endmodule
