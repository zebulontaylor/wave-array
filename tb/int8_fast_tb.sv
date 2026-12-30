`timescale 1ps/1ps

module int8_fast_tb;
    localparam int LAUNCHES = 10000;
    localparam int LATENCY_TWO = 17;
`ifndef INT8_MAPPED
    localparam int LATENCY_ONE = 16;
`endif
    logic clk = 0;
    logic rst, in_valid, in_first, in_last;
    logic [15:0] a, b;
    logic valid_two;
    logic [95:0] sums_two;

`ifdef INT8_SURF
    logic [3:0] fast0 = 0, eval0 = 0, fast1 = 0, eval1 = 0;
    // Schedule each bank from the launch edge, including bubbles and reset.
    // Delayed nonblocking assignments let consecutive pulses overlap.
    always @(posedge clk) begin
        fast0 <= #3200 '1;
        fast0 <= #6460 '0;
        eval0 <= #3350 '1;
        eval0 <= #3550 '0;
        fast1 <= #5700 '1;
        fast1 <= #8530 '0;
        eval1 <= #5850 '1;
        eval1 <= #6050 '0;
    end
`endif

    int8_array #(.MUL_CYCLES(2)) two (
        .clk, .rst, .in_valid, .in_first, .in_last, .a, .b,
        .out_valid(valid_two), .sums(sums_two)
`ifdef INT8_SURF
        , .fast0, .eval0, .fast1, .eval1
`endif
    );

`ifndef INT8_MAPPED
    logic valid_one;
    logic [95:0] sums_one;
    int8_array #(.MUL_CYCLES(1)) one (
        .clk, .rst, .in_valid, .in_first, .in_last, .a, .b,
        .out_valid(valid_one), .sums(sums_one)
    );
`endif

    int cycle = 0, matrices = 0;
    int total [0:3];
    logic [LATENCY_TWO:0] due = 0;
    logic [95:0] expected [0:LATENCY_TWO];

    task automatic check(input int latency, input logic valid, input logic [95:0] sums);
        if (valid !== due[latency])
            $fatal(1, "cycle %0d latency %0d: out_valid %b expected %b",
                   cycle, latency, valid, due[latency]);
        if (valid && sums !== expected[latency])
            $fatal(1, "cycle %0d latency %0d: sums %h expected %h",
                   cycle, latency, sums, expected[latency]);
    endtask

    task automatic step(
        input logic [15:0] rows, cols,
        input logic valid, first, last, reset = 0
    );
        int left, right, lane;
        a = rows;
        b = cols;
        in_valid = valid;
        in_first = first;
        in_last = last;
        rst = reset;

        // Reset cancels even a result due on this edge.
        due = reset ? '0 : {due[LATENCY_TWO-1:0], valid && last};
        for (int i = LATENCY_TWO; i > 0; i--)
            expected[i] = expected[i-1];
        if (valid && !reset) begin
            for (int r = 0; r < 2; r++) begin
                for (int c = 0; c < 2; c++) begin
                    lane = 2*r + c;
                    left = $signed(rows[8*r +: 8]);
                    right = $signed(cols[8*c +: 8]);
                    if (first)
                        total[lane] = 0;
                    total[lane] += left * right;
                    expected[0][24*lane +: 24] = total[lane][23:0];
                end
            end
        end

        #2000 clk = 1;
        #2000 clk = 0;
        check(LATENCY_TWO, valid_two, sums_two);
`ifndef INT8_MAPPED
        check(LATENCY_ONE, valid_one, sums_one);
`endif
        if (due[LATENCY_TWO])
            matrices++;
        cycle++;
    endtask

    initial begin
        int lengths [0:4];
        logic [31:0] state;
        int remaining;
        logic first;

        step(0, 0, 0, 0, 0, 1);
        step(16'h7f80, 16'h807f, 1, 1, 1);
        step(16'h8080, 16'h7f80, 1, 1, 1);
        step(0, 0, 1, 1, 1);
        step(16'h0102, 16'h03fc, 1, 1, 0);
        step(16'hffff, 16'hffff, 0, 1, 1);
        step(16'h7f80, 16'hffff, 1, 0, 1);
        step(16'hff01, 16'h8000, 1, 1, 1);

        // Flush both pending matrices and a partially accumulated matrix.
        step(16'h7f80, 16'h807f, 1, 1, 1);
        step(16'hff02, 16'h8001, 1, 1, 1);
        step(16'h8080, 16'h8080, 1, 1, 0);
        step(16'h1234, 16'h5678, 1, 0, 0);
        step(16'h1234, 16'h5678, 1, 0, 0);
        // Reset on the edge when the first pending matrix would appear.
        repeat (LATENCY_TWO - 5)
            step(16'h1234, 16'h5678, 1, 0, 0);
        step(16'hffff, 16'hffff, 1, 0, 1, 1);
        step(16'hff01, 16'h7f80, 1, 1, 1);

        // Vary the matrix length while keeping the array full.
        state = 32'hc03b_3244;
        remaining = 0;
        for (int i = 0; i < LAUNCHES; i++) begin
            state ^= state << 13;
            state ^= state >> 17;
            state ^= state << 5;
            first = remaining == 0;
            if (first)
                remaining = int'(state[3:0]) + 1;
            remaining--;
            step(state[15:0], state[31:16], 1, first, remaining == 0 || i == LAUNCHES-1);
        end

        // Lane 0 adds 16384 and crosses +2^23 on term 512. Lanes 1
        // and 2 add -16256 and fall below -2^23 on term 517.
        // Check each boundary on both sides and continue past the wrap.
        lengths = '{511, 512, 513, 516, 517};
        foreach (lengths[k]) begin
            for (int i = 0; i < lengths[k]; i++) begin
                if (i == 511 || i == 516)
                    step(16'hffff, 16'hffff, 0, 1, 1);
                step(16'h7f80, 16'h7f80, 1, i == 0, i == lengths[k]-1);
            end
        end
        repeat (LATENCY_TWO + 1)
            step(0, 0, 0, 0, 0);
        $display("PASS int8_fast_tb cycles=%0d matrices=%0d", cycle, matrices);
        $finish;
    end
endmodule
