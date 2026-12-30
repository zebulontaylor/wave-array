`timescale 1ns/1ps

module tiled_tb;
    localparam int LAUNCHES = 10000;
    logic clk = 1'b0;
    logic [31:0] rows, cols;
    logic [39:0] wave_sums, csa_sums, compact_sums, pipe_sums;
    logic [39:0] expected_wave, expected_pipe;
    int cycle = 0;

    tiled_wave wave (.clk, .rows, .cols, .sums(wave_sums));
    tiledcsa_wave csa (.clk, .rows, .cols, .sums(csa_sums));
    tiledcompact_wave compact (.clk, .rows, .cols, .sums(compact_sums));
    tiled_pipe pipe (.clk, .rows, .cols, .sums(pipe_sums));

    function automatic logic [9:0] dot(input logic [15:0] a, b);
        int unsigned total;
        total = 0;
        for (int k = 0; k < 4; k++)
            total += int'(a[4*k +: 4]) * int'(b[4*k +: 4]);
        return total[9:0];
    endfunction

    task automatic launch(input logic [31:0] r, c);
        rows = r;
        cols = c;
        #5 clk = 1'b1;
        #5 clk = 1'b0;
        if (cycle >= 1 && cycle <= LAUNCHES && wave_sums !== expected_wave)
            $fatal(1, "wave launch %0d got %h expected %h", cycle-1, wave_sums, expected_wave);
        if (cycle >= 1 && cycle <= LAUNCHES && csa_sums !== expected_wave)
            $fatal(1, "CSA launch %0d got %h expected %h", cycle-1, csa_sums, expected_wave);
        if (cycle >= 1 && cycle <= LAUNCHES && compact_sums !== expected_wave)
            $fatal(1, "compact launch %0d got %h expected %h", cycle-1, compact_sums, expected_wave);
        if (cycle >= 2 && pipe_sums !== expected_pipe)
            $fatal(1, "pipe launch %0d got %h expected %h", cycle-2, pipe_sums, expected_pipe);

        expected_pipe = expected_wave;
        expected_wave = {dot(r[31:16], c[31:16]), dot(r[31:16], c[15:0]),
                         dot(r[15:0],  c[31:16]), dot(r[15:0],  c[15:0])};
        cycle++;
    endtask

    initial begin
        logic [63:0] state;
        launch('0, '0);
        launch('1, '1);
        launch('0, '0);
        launch(32'h8888_ffff, 32'h1111_8888);
        launch(32'hffff_8888, 32'h8888_1111);
        launch(32'h1234_5678, 32'h9abc_def0);
        for (int bit_idx = 0; bit_idx < 32; bit_idx++) begin
            launch(32'b1 << bit_idx, '1);
            launch('1, 32'b1 << bit_idx);
        end
        state = 64'h2f91_01cb_c03b_3244;
        while (cycle < LAUNCHES) begin
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            launch(state[63:32], state[31:0]);
        end
        launch('0, '0);
        launch('0, '0);
        $display("PASS tiled_tb (%0d launches per tile)", LAUNCHES);
        $finish;
    end
endmodule
