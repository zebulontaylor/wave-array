`timescale 1ps/1fs

module fec_pulses_tb;
    wire [31:0] dense_count, nominal_count;
    pulse_trial #(.DENSE(0)) nominal (.finished(nominal_count));
    pulse_trial #(.DENSE(1)) dense (.finished(dense_count));
    initial begin
        wait (nominal_count && dense_count);
        if (nominal_count != dense_count) $fatal(1, "inconsistent trial lengths");
        $display("PASS fec_pulses_tb cycles=%0d", dense_count);
        $finish;
    end
endmodule

module pulse_trial #(parameter bit DENSE)(output int finished);
    localparam int MAX_WORDS = 32768;
    logic fire = 0;
    logic [79:0] data;
    wire [9:0] t4, f4, t8, f8;
    wire [299:0] t30, f30;
    logic [79:0] stimuli [0:MAX_WORDS-1];
    logic [9:0] expected4 [0:MAX_WORDS-1], expected8 [0:MAX_WORDS-1];
    logic [299:0] expected30 [0:MAX_WORDS-1];
    int period_ps, n;

    fec4_pulses dut4(.word(data[39:0]), .fire, .one(t4), .zero(f4));
    fec8_pulses dut8(.word(data), .fire, .one(t8), .zero(f8));
    fec8x30_pulses dut30(.word(data), .fire, .one(t30), .zero(f30));

    initial begin
        int fd, rc;
        period_ps = DENSE ? dut30.DENSE_PS : dut30.PERIOD_PS;
        fd = $fopen("../fec/bench/kernels.hex", "r");
        if (!fd) $fatal(1, "missing FEC kernel data");
        while (!$feof(fd)) begin
            if (n >= MAX_WORDS) $fatal(1, "too many FEC vectors");
            rc = $fscanf(fd, "%h %h %h %h", stimuli[n], expected4[n], expected8[n], expected30[n]);
            if (rc == -1) break;
            if (rc != 4) $fatal(1, "truncated FEC vector");
            n++;
        end
        $fclose(fd);
        if (n < 3) $fatal(1, "missing pulse burst");
        #3000;
        fork
            begin
                for (int i = 0; i < n; i++) begin
                    data = stimuli[i];
                    #40 fire = 1;
                    if (i == 0 && $test$plusargs("clip")) #10 fire = 0;
                    #(dut30.WIDTH_PS) fire = 0;
                    #(period_ps-dut30.WIDTH_PS-40);
                end
            end
            begin
                #(40 + dut4.DEPTH*dut4.PITCH_PS + dut4.WIDTH_PS/2);
                for (int i = 0; i < n; i++) begin
                    if (t4 !== expected4[i] || f4 !== ~t4) $fatal(1, "fec4 pulse %0d", i);
                    #period_ps;
                end
            end
            begin
                #(40 + dut8.DEPTH*dut8.PITCH_PS + dut8.WIDTH_PS/2);
                for (int i = 0; i < n; i++) begin
                    if (t8 !== expected8[i] || f8 !== ~t8) $fatal(1, "fec8 pulse %0d", i);
                    #period_ps;
                end
            end
            begin
                #(40 + dut30.DEPTH*dut30.PITCH_PS + dut30.WIDTH_PS/2);
                for (int i = 0; i < n; i++) begin
                    if (t30 !== expected30[i] || f30 !== ~t30) $fatal(1, "fec8x30 pulse %0d", i);
                    #period_ps;
                end
            end
            if (DENSE) begin
                // At 135 ps into launch 2, taps 4 and 8 carry launches 1 and 0.
                #(40 + 2*period_ps + 135);
                if ({dut30.fast[0], dut30.fast[4], dut30.fast[8]} !== 3'b111)
                    $fatal(1, "missing three-word overlap");
                $display("FEC_OVERLAP period_ps=%0d levels=0,4,8 words=3", period_ps);
            end
        join
        for (int i = 0; i <= dut4.DEPTH; i++)
            if (dut4.checked[i] != n) $fatal(1, "fec4 missing checks at %0d", i);
        for (int i = 0; i <= dut8.DEPTH; i++)
            if (dut8.checked[i] != n) $fatal(1, "fec8 missing checks at %0d", i);
        for (int i = 0; i <= dut30.DEPTH; i++)
            if (dut30.checked[i] != n) $fatal(1, "fec8x30 missing checks at %0d", i);
        $display("FEC_RAILS period_ps=%0d levels=%0d,%0d,%0d cycles=%0d",
                 period_ps, dut4.DEPTH, dut8.DEPTH, dut30.DEPTH, n);
        finished = n;
    end
endmodule
