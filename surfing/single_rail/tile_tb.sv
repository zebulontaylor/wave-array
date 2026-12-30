`timescale 1ns/1ps

module single_rail_tile_tb;
    localparam int LAUNCHES = 10160;
    logic clk = 0;
    logic [103:0] vectors [0:LAUNCHES-1];
    logic [63:0] word;
    wire [39:0] settled, reference;
    logic [39:0] result [0:2];
    int checked = 0;

    tile dut (.rows(word[31:0]), .cols(word[63:32]), .sums(settled));
    tiled_pipe registered (.clk, .rows(word[31:0]), .cols(word[63:32]), .sums(reference));

    // Match launch k to the registered result at k+2 in the bench.
    always_ff @(posedge clk) begin
        result[0] <= settled;
        result[1] <= result[0];
        result[2] <= result[1];
    end

    initial begin
        $readmemh("../surfing/single_rail/vectors.hex", vectors);
        for (int cycle = 0; cycle < LAUNCHES + 2; cycle++) begin
            word = cycle < LAUNCHES ? vectors[cycle][103:40] : '0;
            #5 clk = 1;
            #5 clk = 0;
            if (cycle >= 2) begin
                if ($isunknown(vectors[checked]) || result[2] !== vectors[checked][39:0]
                    || reference !== vectors[checked][39:0])
                    $fatal(1, "launch %0d word=%h mapped=%h registered=%h expected=%h",
                           checked, vectors[checked][103:40], result[2], reference, vectors[checked][39:0]);
                checked++;
            end
        end
        $display("PASS single_rail_tile_tb (%0d launches)", checked);
        $finish;
    end
endmodule
