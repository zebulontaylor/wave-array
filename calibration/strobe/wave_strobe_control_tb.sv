`timescale 1ps/1fs

module wave_strobe_control_tb;
    bit ref_clk, rst = 1, recalibrate, launch_clk, source_locked, source_parked;
    wire probe, run, launch_enable, drained, fault, source_req;
    wire [14:0] period_ps;
    wire [2:0] strobe_code;
    logic [1:0] reading;
    logic [2:0] history;
    wire [1:0] taps = history[1] == history[2] ? {2{history[1]}} :
                      history[1] ? reading : ~reading;
    always #5000 ref_clk = !ref_clk;
    always_ff @(posedge ref_clk) history <= {history[1:0], probe};

    // Use all three bits, including a transition from 111 to 000.
    wave_strobe_control #(
        .PRESET1({15'd1500, 3'd7}), .PRESET2({15'd2300, 3'd0}),
        .PRESET3({15'd10500, 3'd5}), .EXTRA_DRAIN(1)
    ) dut (.*);

    int launches, remaining;
    always @(posedge launch_clk) if (!rst) begin
        if (launch_enable) begin
            if (!source_req || !source_locked) $fatal(1, "Unlocked launch");
            remaining = 4;
            launches++;
        end else if (remaining) remaining--;
        #1;
        if (drained !== (remaining == 0)) $fatal(1, "Wrong four-edge drain");
    end

    time last_program;
    always @(period_ps or strobe_code) if (!rst) begin
        if (!source_parked || source_locked || source_req || launch_clk || !drained || remaining)
            $fatal(1, "Reprogrammed before parking");
        last_program = $time;
    end
    always @(posedge source_req) if ($time - last_program < 20000)
        $fatal(1, "Restarted before two reference periods of settling");

    initial begin
        repeat (2) begin
            #5000 launch_clk = 1;
            #5000 launch_clk = 0;
        end
        forever begin
            @(posedge source_req);
            source_parked = 0;
            #40137 source_locked = 1;
            while (source_req) begin
                #(period_ps / 2);
                if (source_req) begin
                    launch_clk = 1;
                    #(period_ps / 2) launch_clk = 0;
                end
            end
            #20000 source_locked = 0;
        end
    end

    task automatic exercise(input logic [1:0] next_reading, input int period, code);
        int previous;
        previous = launches;
        reading = next_reading;
        source_parked = 1;
        @(posedge source_req);
        if (period_ps !== period || strobe_code !== code || fault)
            $fatal(1, "Wrong program for %b", reading);
        wait (run);
        // Stop before the first launch. The controller must still wait
        // for the bridge to acknowledge activity and drain its last word.
        @(negedge ref_clk);
        recalibrate = 1;
        @(negedge ref_clk);
        recalibrate = 0;
        wait (!source_req && !source_locked);
        if (!drained || remaining || launches == previous || launch_clk)
            $fatal(1, "Stopped before drain");
        repeat (35) begin
            @(negedge ref_clk);
            if (probe || source_req || fault || period_ps !== period || strobe_code !== code)
                $fatal(1, "Used the source before its parked acknowledgment");
        end
    endtask

    initial begin
        #10000000 $fatal(1, "Timeout");
    end
    initial begin
        repeat (4) @(negedge ref_clk);
        rst = 0;
        exercise(2'b11, 1500, 7);
        exercise(2'b01, 2300, 0);
        exercise(2'b00, 10500, 5);
        exercise(2'b11, 1500, 7);
        reading = 2'b10;
        source_parked = 1;
        wait (fault);
        if (source_req || run || launch_enable || period_ps !== 1500 || strobe_code !== 7)
            $fatal(1, "Accepted an invalid reading");
        $display("PASS wave_strobe_control_tb");
        $finish;
    end
endmodule
