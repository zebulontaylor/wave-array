`timescale 1ns/1ps

module elastic_tile_case #(
    parameter bit PIPELINED = 1'b1
) (output bit done);
    localparam int K = PIPELINED ? 2 : 1;
    localparam int DEPTH = K + 3;
    logic clk = 0;
    logic rst, in_valid, in_ready, out_valid, out_ready;
    logic [31:0] rows, cols;
    logic [39:0] sums;

    elastic_tile #(.PIPELINED(PIPELINED)) dut (.*);

    function automatic logic [39:0] product(input logic [31:0] a, b);
        for (int r = 0; r < 2; r++) begin
            for (int c = 0; c < 2; c++) begin
                int unsigned value;
                value = 0;
                for (int i = 0; i < 4; i++)
                    value += int'(a[16*r + 4*i +: 4]) * int'(b[16*c + 4*i +: 4]);
                product[10*(2*r+c) +: 10] = value[9:0];
            end
        end
    endfunction

    typedef struct packed {
        int edge_in;
        logic [39:0] data;
    } transaction;
    transaction expected[$];
    int cycle, accepted, delivered, flushed, peak, releases;
    int first_latency = -1;
    bit held, check_release;
    bit [31:0] seed = 32'hd04a_cafe;

    // Drive on the falling edge. Compare transfers before the next rising edge.
    task automatic step(input bit reset, offer, consume);
        bit valid, ready;
        transaction item;
        rst = reset;
        in_valid = held || offer;
        out_ready = consume;
        if (!held) begin
            seed = 32'd1664525 * seed + 32'd1013904223;
            rows = seed;
            seed = 32'd1664525 * seed + 32'd1013904223;
            cols = seed;
            if (accepted == 0) begin
                rows = '1;
                cols = '1;
            end
        end
        #5;
        ready = !rst && expected.size() < DEPTH;
        valid = 0;
        if (!rst && expected.size() > 0) begin
            item = expected[0];
            valid = cycle >= item.edge_in + K + 2;
        end
        if (in_ready !== ready || out_valid !== valid)
            $fatal(1, "K=%0d cycle=%0d ready/valid=%b/%b expected=%b/%b count=%0d",
                   K, cycle, in_ready, out_valid, ready, valid, expected.size());
        if (check_release && !rst) begin
            if (!in_ready)
                $fatal(1, "K=%0d missing credit after full release", K);
            releases++;
        end
        check_release = expected.size() == DEPTH && out_valid && out_ready;
        if (valid && sums !== item.data)
            $fatal(1, "K=%0d cycle=%0d launch=%0d sums=%h expected=%h",
                   K, cycle, item.edge_in, sums, item.data);

        held = !rst && in_valid && !in_ready;
        if (rst) begin
            flushed += expected.size();
            expected.delete();
        end else begin
            if (out_valid && out_ready) begin
                item = expected.pop_front();
                if (first_latency < 0)
                    first_latency = cycle - item.edge_in;
                delivered++;
            end
            if (in_valid && in_ready) begin
                item.edge_in = cycle;
                item.data = product(rows, cols);
                expected.push_back(item);
                accepted++;
                if (expected.size() > peak)
                    peak = expected.size();
            end
        end
        clk = 1;
        #5 clk = 0;
        cycle++;
    endtask

    task automatic drain;
        repeat (2*DEPTH + 1) step(0, 0, 1);
        if (held || expected.size() != 0 || out_valid !== 0)
            $fatal(1, "K=%0d failed to drain at cycle %0d", K, cycle);
    endtask

    initial begin
        int before_stream;
        bit [31:0] traffic;
        step(1, 1, 1);
        before_stream = accepted;
        repeat (64) step(0, 1, 1);
        if (accepted - before_stream != 64 || first_latency != K + 2)
            $fatal(1, "K=%0d continuous stream stalled or late", K);
        drain();

        // Two consecutive launches must survive a stall longer than the FIFO.
        repeat (2) step(0, 1, 0);
        repeat (32) step(0, 0, 0);
        drain();

        // Keep the next offer live across saturation and the first dequeue.
        repeat (32) step(0, 1, 0);
        repeat (16) step(0, 1, 1);
        drain();

        // At saturation some results are queued and the rest are in flight.
        repeat (DEPTH) step(0, 1, 0);
        step(1, 1, 1);
        repeat (2) step(0, 1, 0);
        step(1, 0, 0);
        repeat (2) step(0, 1, 1);
        drain();

        traffic = 32'hb00b_1e55;
        repeat (1024) begin
            traffic = 32'd1664525 * traffic + 32'd1013904223;
            step(0, traffic[21], traffic[30]);
        end
        drain();
        if (peak != DEPTH || releases == 0 || flushed != DEPTH + 2 ||
            accepted != delivered + flushed)
            $fatal(1, "K=%0d missing saturation, credit return or drain", K);
        $display("K=%0d cycles=%0d accepted=%0d delivered=%0d flushed=%0d peak=%0d fifo_bits=%0d first_latency=%0d full_releases=%0d",
                 K, cycle, accepted, delivered, flushed, peak, 40*peak, first_latency, releases);
        done = 1;
    end
endmodule

module elastic_tile_tb;
    wire wave_done, pipe_done;
    elastic_tile_case #(.PIPELINED(0)) wave_case (.done(wave_done));
    elastic_tile_case #(.PIPELINED(1)) pipe_case (.done(pipe_done));

    initial begin
        wait (wave_done && pipe_done);
        $display("PASS elastic_tile_tb");
        $finish;
    end
endmodule
