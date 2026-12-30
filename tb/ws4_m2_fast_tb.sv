`timescale 1ns/1ps

module ws4_m2_fast_tb;
    // The snapshot follows the last input by seven edges. The CPA takes eight more.
    localparam int LAT = 15;
    logic clk = 0;
    logic rst, w_load, in_valid, in_first, in_last;
    logic [15:0] w_in, a;
    logic [15:0] east, ref_east, sum, ref_sum;
    logic valid, ref_valid;
    logic [1:0] col, ref_col;

    ws4_m2_array4 dut (
        .clk, .rst, .w_load, .w_in, .in_valid, .in_first, .in_last, .a,
        .a_east(east), .out_valid(valid), .out_col(col), .out_sum(sum)
    );
    ws4_macro_array #(.DOT_CYCLES(5)) baseline (
        .clk, .rst, .w_load, .w_in, .in_valid, .in_first, .in_last, .a,
        .a_east(ref_east), .out_valid(ref_valid), .out_col(ref_col), .out_sum(ref_sum)
    );

    int cycle = 0, outputs = 0;
    logic [15:0] weights [0:3], acc [0:3];
    logic [LAT+3:0] due = '0;
    logic [17:0] expected [0:LAT+3];
    logic [31:0] state = 32'h9e37_79b9;

    function automatic logic [15:0] next_word();
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        return state[15:0];
    endfunction

    task automatic step(input logic [15:0] act, input logic send, first, last,
                        input logic load = 0, input logic [15:0] row = 0,
                        input logic reset = 0);
        a = act;
        in_valid = send;
        in_first = first;
        in_last = last;
        w_load = load;
        w_in = row;
        rst = reset;
        #5 clk = 1;

        if (load) begin
            for (int r = 3; r > 0; r--)
                weights[r] = weights[r-1];
            weights[0] = row;
        end
        due = reset ? '0 : due >> 1;
        for (int i = 0; i < LAT+3; i++)
            expected[i] = expected[i+1];
        if (send && !reset) begin
            for (int c = 0; c < 4; c++) begin
                if (first)
                    acc[c] = 0;
                for (int r = 0; r < 4; r++)
                    acc[c] += act[4*r +: 4] * weights[r][4*c +: 4];
                if (last) begin
                    due[LAT+c] = 1;
                    expected[LAT+c] = {c[1:0], acc[c]};
                end
            end
        end

        #5 clk = 0;
        if (east !== act || ref_east !== act || valid !== due[0] || ref_valid !== due[0])
            $fatal(1, "cycle %0d east=%h/%h expected=%h valid=%b/%b expected=%b",
                   cycle, east, ref_east, act, valid, ref_valid, due[0]);
        if (valid) begin
            if ({col, sum} !== expected[0] || {ref_col, ref_sum} !== expected[0])
                $fatal(1, "cycle %0d fast=%0d:%h baseline=%0d:%h expected=%0d:%h",
                       cycle, col, sum, ref_col, ref_sum, expected[0][17:16], expected[0][15:0]);
            outputs++;
        end
        cycle++;
    endtask

    initial begin
        int length;
        step(0, 0, 0, 0, 0, 0, 1);
        repeat (4) step(0, 0, 0, 0, 1, 16'hffff);
        // Wrap the 16-bit accumulator, then cancel a pending drain.
        for (int k = 0; k < 80; k++)
            step(16'hffff, 1, k == 0, k == 79);
        for (int k = 0; k < 4; k++)
            step(16'ha5a5, 1, k == 0, k == 3);
        repeat (LAT-1) step(0, 0, 0, 0);
        step(0, 0, 0, 0, 0, 0, 1);

        for (int m = 0; m < 1000; m++) begin
            if (m % 50 == 0) begin
                repeat (LAT+4) step(0, 0, 0, 0);
                repeat (4) step(0, 0, 0, 0, 1, next_word());
            end
            // Four beats per matrix keep all four output columns busy.
            length = m < 16 ? 4 : 4 + (int'(next_word()) % 16);
            for (int k = 0; k < length; k++) begin
                if (m >= 16 && state[2:0] == 0)
                    step(next_word(), 0, 1, 1);
                step(next_word(), 1, k == 0, k == length-1);
            end
        end
        repeat (LAT+4) step(0, 0, 0, 0);
        $display("PASS ws4_m2_fast_tb cycles=%0d outputs=%0d", cycle, outputs);
        $finish;
    end
endmodule
