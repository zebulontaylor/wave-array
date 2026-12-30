`timescale 1ns/1ps

module dot4_tb;
    logic clk = 1'b0;
    logic rst, in_valid;
    logic [31:0] rows, cols;
    logic [39:0] pipe_sums, wave_sums;
    logic [9:0] csa_sum, cut_sum;
    logic pipe_valid, wave_valid;

    dot4_tile pipe (
        .clk, .rst, .in_valid, .rows, .cols,
        .out_valid(pipe_valid), .sums(pipe_sums)
    );

    // The zero-delay wave model captures one cycle after launch.
    dot4_tile #(.PIPELINED(1'b0)) wave (
        .clk, .rst, .in_valid, .rows, .cols,
        .out_valid(wave_valid), .sums(wave_sums)
    );

    // Exercise each experimental kernel on row 0 and column 0.
    dot4csa_wave csa (.clk, .a(rows[15:0]), .b(cols[15:0]), .sum(csa_sum));
    dot4cut_pipe cut (.clk, .a(rows[15:0]), .b(cols[15:0]), .sum(cut_sum));

    function automatic logic [39:0] reference_tile(
        input logic [31:0] row_data,
        input logic [31:0] col_data
    );
        int unsigned total;
        for (int r = 0; r < 2; r++) begin
            for (int c = 0; c < 2; c++) begin
                total = 0;
                for (int k = 0; k < 4; k++)
                    total += int'(row_data[16*r + 4*k +: 4])
                           * int'(col_data[16*c + 4*k +: 4]);
                reference_tile[10*(2*r + c) +: 10] = total[9:0];
            end
        end
    endfunction

    int cycle = 0;
    logic [39:0] expected_pipe, expected_wave;
    logic [2:0] valid_history = '0;

    task automatic step(
        input logic [31:0] row_data,
        input logic [31:0] col_data,
        input logic valid,
        input logic reset
    );
        rows = row_data;
        cols = col_data;
        in_valid = valid;
        rst = reset;
        valid_history = rst ? '0 : {valid_history[1:0], in_valid};

        #5 clk = 1'b1;
        #5 clk = 1'b0;

        if (pipe_valid !== valid_history[2] || wave_valid !== valid_history[1])
            $fatal(1, "cycle %0d: valid pipe/wave %b/%b expected %b/%b",
                   cycle, pipe_valid, wave_valid, valid_history[2], valid_history[1]);

        // Check raw data after warm-up, including bubbles and reset cycles.
        if (cycle >= 2 && pipe_sums !== expected_pipe)
            $fatal(1, "cycle %0d: pipe sums %h expected %h", cycle, pipe_sums, expected_pipe);
        if (cycle >= 1 && wave_sums !== expected_wave)
            $fatal(1, "cycle %0d: wave sums %h expected %h", cycle, wave_sums, expected_wave);
        if (cycle >= 1 && csa_sum !== expected_wave[9:0])
            $fatal(1, "cycle %0d: csa sum %h expected %h", cycle, csa_sum, expected_wave[9:0]);
        if (cycle >= 2 && cut_sum !== expected_pipe[9:0])
            $fatal(1, "cycle %0d: cut sum %h expected %h", cycle, cut_sum, expected_pipe[9:0]);

        expected_pipe = expected_wave;
        expected_wave = reference_tile(rows, cols);
        cycle++;
    endtask

    initial begin
        logic [31:0] seed, row_data;

        step('0, '0, 0, 1);
        step('1, '1, 1, 0);
        step('0, '0, 1, 0);
        // Four 8 × 8 products carry into bit 8. Four 15 × 1 products
        // contribute both carry bits from the low nibble.
        step(32'h8888_8888, 32'h8888_8888, 1, 0);
        step('1, 32'h1111_1111, 1, 0);
        step('1, '1, 1, 0);
        step(32'h1234_5678, 32'h9abc_def0, 1, 0);
        step(32'h0001_0010, 32'h0100_1000, 0, 0);
        step(32'hf000_00f0, 32'h8000_0080, 1, 0);
        step(32'h1234_4321, 32'hffff_0001, 1, 1);

        seed = 32'h1234_5678;
        for (int i = 0; i < 508; i++) begin
            seed = 32'd1664525 * seed + 32'd1013904223;
            row_data = seed;
            seed = 32'd1664525 * seed + 32'd1013904223;
            step(row_data, seed, i % 7 != 0, 0);
        end
        step('0, '0, 0, 0);
        step('0, '0, 0, 0);
        $display("PASS dot4_tb (%0d cycles)", cycle);
        $finish;
    end
endmodule
