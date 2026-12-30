`timescale 1ns/1ps

module surfing_tb;
    localparam int LAUNCHES = 10000;
    logic clk = 0, rst = 1, in_valid = 0;
    logic [63:0] word;
    wire [39:0] one, zero, expected;
    wire out_valid;
    logic [39:0] launch_result [0:2];
    int checked = 0;

    surf_tile dut (.word, .one, .zero);
    dot4_tile reference_tile (
        .clk, .rst, .in_valid, .rows(word[31:0]), .cols(word[63:32]),
        .out_valid, .sums(expected)
    );

    task automatic step(input logic [63:0] data, input logic active = 1);
        word = data;
        in_valid = active;
        #5;
        if (active && ((one ^ zero) !== '1))
            $fatal(1, "invalid dual-rail result for %h, one=%h zero=%h", word, one, zero);

        // Align the combinational result to the reference's two-cycle latency.
        launch_result[2] = launch_result[1];
        launch_result[1] = launch_result[0];
        launch_result[0] = one;
        clk = 1;
        #5 clk = 0;
        if (out_valid) begin
            if (launch_result[2] !== expected)
                $fatal(1, "launch %0d got %h expected %h", checked, launch_result[2], expected);
            checked++;
        end
    endtask

    initial begin
        logic [63:0] state;
        step('0, 0);
        rst = 0;
        repeat (8) begin
            step('0);
            step('1);
        end
        for (int i = 0; i < 64; i++)
            step(64'b1 << i);
        for (int i = 0; i < 64; i++)
            step(~(64'b1 << i));
        repeat (8) begin
            step(64'h55555555aaaaaaaa);
            step(64'haaaaaaaa55555555);
        end
        state = 64'hd1b54a32d192ed03;
        for (int i = 160; i < LAUNCHES; i++) begin
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            step(state);
        end
        step('0, 0);
        step('0, 0);
        if (checked != LAUNCHES)
            $fatal(1, "checked %0d results, expected %0d", checked, LAUNCHES);
        $display("PASS surfing_tb (%0d launches)", checked);
        $finish;
    end
endmodule
