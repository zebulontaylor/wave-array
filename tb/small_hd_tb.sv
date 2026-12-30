`timescale 1ns/1ps

module small_hd_tb;
    localparam int LAUNCHES = 10000;
    logic clk = 1'b0;
    logic [11:0] a, b;
    logic [7:0] pipe_result, wave_result;

    small_hd_pipe pipe (.clk, .a, .b, .result(pipe_result));
    small_hd_wave wave (.clk, .a, .b, .result(wave_result));

    function automatic logic [7:0] distance(
        input logic [11:0] left,
        input logic [11:0] right
    );
        logic [11:0] difference;
        difference = left ^ right;
        for (int lane = 0; lane < 4; lane++)
            distance[2*lane +: 2] = 2'($countones(difference[3*lane +: 3]));
    endfunction

    initial begin
        logic [7:0] expected_pipe, expected_wave;
        logic [31:0] seed;
        seed = 32'hd15a_4ce5;
        for (int i = 0; i < LAUNCHES + 2; i++) begin
            seed = seed * 32'd1664525 + 32'd1013904223;
            a = seed[31:20];
            // Cover all 4096 mismatch patterns before independent random pairs.
            if (i < 4096)
                b = a ^ i[11:0];
            else
                b = seed[19:8];

            #5 clk = 1'b1;
            #5 clk = 1'b0;
            if (i >= 1 && i <= LAUNCHES && wave_result !== expected_wave)
                $fatal(1, "launch %0d wave %h expected %h", i-1, wave_result, expected_wave);
            if (i >= 2 && pipe_result !== expected_pipe)
                $fatal(1, "launch %0d pipe %h expected %h", i-2, pipe_result, expected_pipe);
            expected_pipe = expected_wave;
            expected_wave = distance(a, b);
        end
        $display("PASS small_hd_tb (%0d launches)", LAUNCHES);
        $finish;
    end
endmodule
