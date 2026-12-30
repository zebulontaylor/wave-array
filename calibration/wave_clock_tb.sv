`timescale 1ns/1ps

module wave_clock_tb;
    logic ref_clk = 0, tile_clk = 0, rst = 1;
    logic recalibrate, clk_locked, probe, clk_req, run, fault, drained, launch_enable;
    logic [1:0] taps, clk_code;
    wave_clock dut (.*);
    wave_clock_bridge bridge (.*);
    always #5 ref_clk = !ref_clk;
    always #4 tile_clk = !tile_clk;

    // Model the fastest and slowest permitted tap responses. The launch
    // and sensor flops add two edges before even the fastest response.
    logic [5:0] history;
    logic [1:0] rising, falling, high_level, low_level, slip;
    always_ff @(posedge ref_clk) history <= {history[4:0], probe};
    always_comb begin
        case ({history[1], history[5]})
            2'b10: taps = rising;
            2'b01: taps = falling;
            2'b11: taps = high_level;
            2'b00: taps = low_level;
            default: taps = 'x;
        endcase
        // The middle bin normally reaches the near tap in one cycle
        // and the far tap in two. Delay selected near-tap edges by one.
        if (|slip) begin
            taps[1] = history[2];
            taps[0] = (history[1] ? slip[0] : slip[1]) ? history[2] : history[1];
        end
    end

    int launches, until_read;
    always @(posedge tile_clk) begin
        if (rst) until_read = 0;
        else if (launch_enable) begin
            if (clk_req !== 1) $fatal(1, "Launch without a clock request");
            launches++;
            until_read = 3;
        end else if (until_read != 0) until_read--;
        #0.1;
        if (drained !== (until_read == 0))
            $fatal(1, "Drain mismatch with %0d edges to consumption", until_read);
    end

    task automatic tick;
        @(posedge ref_clk);
        #0.1;
    endtask

    task automatic reset_case(input logic [1:0] rise, fall);
        rst = 1;
        recalibrate = 0;
        clk_locked = 0;
        slip = 0;
        rising = rise;
        falling = fall;
        low_level = 0;
        high_level = 3;
        repeat (3) tick();
        if ({probe, clk_code, clk_req, run, fault, launch_enable, drained} !== 8'b1)
            $fatal(1, "Reset left a request or a launch active");
        rst = 0;
    endtask

    task automatic reject;
        repeat (30) begin
            tick();
            if ({clk_req, run, launch_enable} !== 0)
                $fatal(1, "Accepted bad sensor pair %b/%b", rising, falling);
        end
        if (fault !== 1)
            $fatal(1, "No fault for pair %b/%b with slip %b", rising, falling, slip);
    endtask

    task automatic start(input logic [1:0] code);
        for (int i = 1; i <= 26; i++) begin
            tick();
            if (probe !== (i >= 10 && i < 18) || clk_req !== (i == 26) ||
                {run, fault, launch_enable} !== 0)
                $fatal(1, "Incorrect startup on reference edge %0d", i);
        end
        if (clk_code !== code) $fatal(1, "Expected code %b, got %b", code, clk_code);

        // A single high sample does not constitute a stable lock.
        clk_locked = 1;
        tick();
        clk_locked = 0;
        repeat (6) begin
            tick();
            if ({clk_req, run, fault, launch_enable} !== 4'b1000)
                $fatal(1, "Started before stable lock");
        end
        clk_locked = 1;
        for (int i = 1; i <= 4; i++) begin
            tick();
            if (run !== (i == 4) || clk_req !== 1 || clk_code !== code || fault !== 0)
                $fatal(1, "Bad lock handshake on edge %0d", i);
        end
    endtask

    task automatic stop_and_retrain;
        logic [1:0] old_code;
        old_code = clk_code;
        recalibrate = 1;
        tick();
        recalibrate = 0;
        while (clk_req) begin
            if (fault !== 0 || clk_code !== old_code)
                $fatal(1, "Code changed before end of drain");
            tick();
        end
        if ({run, drained, launch_enable} !== 3'b010 || until_read != 0)
            $fatal(1, "Changed clock with work outstanding");
        // Leave lock asserted across the old request. A stale lock must
        // block both new probes and requests, even for an unchanged code.
        repeat (30) begin
            tick();
            if ({probe, clk_req, run, fault} !== 0 || clk_code !== old_code)
                $fatal(1, "Reused the previous lock");
        end
        clk_locked = 0;
    endtask

    initial begin
        #50000 $fatal(1, "Timed out waiting for a clock handshake");
    end

    initial begin
        int before_start;
        for (int r = 0; r < 4; r++) begin
            for (int f = 0; f < 4; f++) begin
                if (r == 2 || f != 3-r) begin
                    reset_case(r[1:0], f[1:0]);
                    reject();
                end
            end
        end
        reset_case(2'bx1, 2'b10);
        reject();
        reset_case(2'b01, 2'b1x);
        reject();
        reset_case(2'b00, 2'b11);
        low_level = 2'b01;
        reject();
        reset_case(2'b00, 2'b11);
        high_level = 2'b10;
        reject();
        reset_case(2'b01, 2'b10);
        repeat (14) tick();
        low_level = 2'b10;
        reject();
        reset_case(2'b01, 2'b10);
        slip = 2'b01;
        reject();
        reset_case(2'b01, 2'b10);
        slip = 2'b10;
        reject();

        // A consistent slip on both polarities aliases a legitimate code.
        reset_case(2'b01, 2'b10);
        slip = 2'b11;
        start(3);
        $display("Both near-tap edges delayed by one cycle select code 3");

        reset_case(2'b00, 2'b11);
        repeat (13) tick();
        if (probe !== 1) $fatal(1, "Expected a probe before reset");

        reset_case(2'b11, 2'b00);
        start(1);
        before_start = launches;
        stop_and_retrain();
        if (launches == before_start) $fatal(1, "Stale idle acknowledgement");

        rising = 2'b01;
        falling = 2'b10;
        start(2);
        repeat (30) tick();
        if (launch_enable !== 1) $fatal(1, "Failed to enable steady traffic");
        stop_and_retrain();

        rising = 2'b00;
        falling = 2'b11;
        start(3);
        repeat (12) tick();
        clk_locked = 0;
        repeat (10) tick();
        if ({fault, run, launch_enable, clk_req} !== 4'b1001 || clk_code !== 3)
            $fatal(1, "Lock loss did not stop traffic and freeze the request");
        clk_locked = 1;
        recalibrate = 1;
        repeat (30) tick();
        if ({fault, run, clk_req} !== 3'b101) $fatal(1, "Lock loss must require reset");

        reset_case(2'b01, 2'b10);
        start(2);
        repeat (8) tick();
        reset_case(2'b11, 2'b00);
        start(1);
        repeat (10) tick();
        if (launch_enable !== 1) $fatal(1, "No launches after reset");
        $display("PASS wave_clock_tb (%0d launches, 3 codes, 20 rejected cases)", launches);
        $finish;
    end
endmodule
