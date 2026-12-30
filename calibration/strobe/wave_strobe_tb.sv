`timescale 1ps/1fs

module wave_strobe_tb;
    bit ref_clk, source_clk, source_parked, source_locked, recalibrate;
    bit rst = 1;
    wire [1:0] taps;
    wire probe, run, launch_enable, drained, fault, source_req, launch_clk, capture_clk;
    wire [14:0] period_ps;
    wire [2:0] strobe_code;
    wave_strobe_presets dut (.*);

    // Drive the routed sensor halfway between reference edges so the
    // controller's zero-delay probe cannot overtake the local launch clock.
    bit sensor_input;
    delay_sensor_wave sensor (.clk(ref_clk), .probe(sensor_input), .taps);
    always #5000 ref_clk = !ref_clk;
    always @(negedge ref_clk) sensor_input <= probe;

    // Exercise every setting independently of the sensor-selected program.
    bit sweep_clk;
    bit [2:0] sweep_code;
    wire sweep_launch, sweep_capture;
    wave_strobe sweep (.clk(sweep_clk), .code(sweep_code),
                       .launch_clk(sweep_launch), .capture_clk(sweep_capture));

    initial begin
`ifdef CORNER_FF
        $sdf_annotate("../gate/@TRIAL@/ff.sdf", dut.strobe, , , "MAXIMUM");
        $sdf_annotate("../gate/@TRIAL@/ff.sdf", sweep, , , "MAXIMUM");
        $sdf_annotate("../gate/@TRIAL@/sensor_ff.sdf", sensor, , , "MAXIMUM");
`elsif CORNER_TT
        $sdf_annotate("../gate/@TRIAL@/tt.sdf", dut.strobe, , , "MAXIMUM");
        $sdf_annotate("../gate/@TRIAL@/tt.sdf", sweep, , , "MAXIMUM");
        $sdf_annotate("../gate/@TRIAL@/sensor_tt.sdf", sensor, , , "MAXIMUM");
`elsif CORNER_SS
        $sdf_annotate("../gate/@TRIAL@/ss.sdf", dut.strobe, , , "MAXIMUM");
        $sdf_annotate("../gate/@TRIAL@/ss.sdf", sweep, , , "MAXIMUM");
        $sdf_annotate("../gate/@TRIAL@/sensor_ss.sdf", sensor, , , "MAXIMUM");
`endif
    end

    int log_fd, launches, until_read;
    time programmed, last_fall;
    function automatic time now_fs();
        return $realtime * 1000;
    endfunction

    always @(sweep_clk) if (log_fd) $fdisplay(log_fd, "S %0d %b", now_fs(), sweep_clk);
    always @(sweep_launch) if (log_fd) $fdisplay(log_fd, "L %0d %b", now_fs(), sweep_launch);
    always @(sweep_capture) if (log_fd) $fdisplay(log_fd, "C %0d %b", now_fs(), sweep_capture);
    always @(source_clk) if (log_fd && !rst) $fdisplay(log_fd, "S %0d %b", now_fs(), source_clk);
    always @(launch_clk) if (log_fd && !rst)
        $fdisplay(log_fd, "L %0d %b %b", now_fs(), launch_clk, launch_enable);
    always @(capture_clk) if (log_fd && !rst) $fdisplay(log_fd, "C %0d %b", now_fs(), capture_clk);

    always @(posedge fault) $fatal(1, "Sensor or clock fault");
    always @(negedge source_clk) last_fall = now_fs();
    always @(period_ps or strobe_code) if (!rst) begin
        if (source_req || source_locked || !source_parked || !drained ||
            {source_clk, launch_clk, capture_clk} !== 0 || now_fs() - last_fall < 10000000)
            $fatal(1, "Changed a live setting");
        programmed = now_fs();
    end
    always @(posedge source_req) begin
        if (!source_parked || now_fs() - programmed < 20000000)
            $fatal(1, "Started before the select lines settled");
        $fdisplay(log_fd, "AUTO %0d %0d %0d", now_fs(), strobe_code, period_ps);
    end
    always @(negedge source_req) if (!rst) begin
        if (!drained || run || launch_enable || until_read != 0)
            $fatal(1, "Released the source before drain");
        $fdisplay(log_fd, "STOP %0d", now_fs());
    end
    always @(posedge probe) if (!source_parked || source_locked)
        $fatal(1, "Started a probe before the source parked");
    always @(posedge launch_clk) if (!rst) begin
        if (launch_enable) begin
            if (!source_req || !source_locked) $fatal(1, "Launch without a locked source");
            launches++;
            until_read = 3;
        end else if (until_read) until_read--;
        #1;
        if (drained !== (until_read == 0)) $fatal(1, "Drain mismatch");
    end

    // The model honors whole pulses even if STOP arrives during a high.
    initial begin
        wait (!rst);
        forever begin
            @(posedge source_req);
            source_parked <= 0;
            #40137;
            source_locked = 1;
            while (source_req) begin
                #(period_ps / 2);
                if (source_req) begin
                    source_clk = 1;
                    #(period_ps / 2);
                    source_clk = 0;
                end
            end
            // Delay the parked acknowledgment beyond a whole probe interval.
            #30000;
            source_locked = 0;
            #300000;
            if ({source_clk, launch_clk, capture_clk} !== 0) $fatal(1, "Clock failed to park");
            source_parked = 1;
            $fdisplay(log_fd, "PARK %0d", now_fs());
        end
    end

    initial begin
        #100000000 $fatal(1, "Timeout");
    end

    initial begin
        string trace;
        if (!$value$plusargs("trace=%s", trace)) $fatal(1, "Need a trace file");
        #50000;
        log_fd = $fopen(trace, "w");
        if (!log_fd) $fatal(1, "Cannot open trace");
        for (int i = 0; i < 8; i++) begin
            sweep_code = i;
            #20000;
            $fdisplay(log_fd, "SWEEP %0d %0d", now_fs(), i);
            repeat (16) begin
                sweep_clk = 1;
                #5000;
                sweep_clk = 0;
                #5000;
            end
            #20000;
        end
        // Clock the launch-domain reset before the first request.
        repeat (2) begin
            source_clk = 1;
            #5000;
            source_clk = 0;
            #5000;
        end
        #20000;
        source_parked = 1;
        @(negedge ref_clk);
        rst = 0;
        for (int i = 1; i <= 2; i++) begin
            wait (launches >= i * 1024);
            @(negedge ref_clk);
            recalibrate = 1;
            @(negedge ref_clk);
            recalibrate = 0;
            wait (!source_req && source_parked);
        end
        #1;
        $fclose(log_fd);
        $display("PASS wave_strobe_tb");
        $finish;
    end
endmodule
