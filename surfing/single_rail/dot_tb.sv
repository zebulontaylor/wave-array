`timescale 1ns/1ps

module single_rail_dot_tb;
    localparam int LAUNCHES = 10108;
    logic clk = 0;
    logic [41:0] vectors [0:LAUNCHES-1];
    logic [31:0] word;
    wire [9:0] settled, reference;
    logic [9:0] result [0:2];
    int checked = 0;

    dot dut (.a(word[15:0]), .b(word[31:16]), .sum(settled));
    dot4_pipe registered (.clk, .a(word[15:0]), .b(word[31:16]), .sum(reference));

    // Align launch k with dot4_pipe at edge k+2.
    always_ff @(posedge clk) begin
        result[0] <= settled;
        result[1] <= result[0];
        result[2] <= result[1];
    end

    initial begin
        $readmemh("../surfing/single_rail_dot/vectors.hex", vectors);
        for (int cycle = 0; cycle < LAUNCHES + 2; cycle++) begin
            word = cycle < LAUNCHES ? vectors[cycle][41:10] : '0;
            #5 clk = 1;
            #5 clk = 0;
            if (cycle >= 2) begin
                if ($isunknown(vectors[checked]) || result[2] !== vectors[checked][9:0]
                    || reference !== vectors[checked][9:0])
                    $fatal(1, "launch %0d word=%h mapped=%h registered=%h expected=%h",
                           checked, vectors[checked][41:10], result[2], reference, vectors[checked][9:0]);
                checked++;
            end
        end
        $display("PASS single_rail_dot_tb (%0d launches)", checked);
        $finish;
    end
endmodule
