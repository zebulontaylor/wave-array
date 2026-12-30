`timescale 1ns/1ps

module csa_explore_tb;
    bit clk;
    logic [15:0] a, b;
    wire [9:0] result [0:4];
    dot4csa_group_wave     grouped   (.clk, .a, .b, .sum(result[0]));
    dot4csa_sym_wave       symmetric (.clk, .a, .b, .sum(result[1]));
    dot4csa_group_sym_wave group_sym (.clk, .a, .b, .sum(result[2]));
    dot4csa_mux_wave       muxed     (.clk, .a, .b, .sum(result[3]));
    dot4csa_group_mux_wave group_mux (.clk, .a, .b, .sum(result[4]));

    initial begin
        logic [31:0] state;
        int unsigned expected;
        state = 32'h4619_1717;
        for (int i = 0; i <= 10000; ++i) begin
            state = state * 32'd1664525 + 32'd1013904223;
            if (i < 16) {a,b} = i[0] ? '1 : '0;
            else if (i < 32) {a,b} = i[0] ? 32'h8888_8888 : 32'hffff_1111;
            else {a,b} = state;
            #5 clk = 1;
            #5 clk = 0;
            // Each zero-delay wave output belongs to the previous launch.
            if (i > 0)
                for (int k = 0; k < 5; ++k)
                    if (result[k] !== expected[9:0])
                        $fatal(1, "variant %0d launch %0d got %h expected %d",
                               k, i-1, result[k], expected);
            expected = 0;
            for (int j = 0; j < 4; ++j)
                expected += int'(a[4*j +: 4]) * int'(b[4*j +: 4]);
        end
        $display("PASS csa_explore_tb 5 variants x 10000 launches");
        $finish;
    end
endmodule
