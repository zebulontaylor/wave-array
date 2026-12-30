`timescale 1ps/1fs

module fec_products_tb;
    logic clk = 0, rst, in_valid;
    logic [79:0] data;
    wire [299:0] syndrome;
    wire [159:0] locator;
    wire [149:0] evaluator;
    wire [4:0] degree;
    wire [79:0] delta;
    wire [3:0] root_count;
    wire sv, kv, ev, key_failed, failed;
    int fd, log_fd, cycles, i;

    fec_stream stream(.clk, .rst, .in_valid, .data, .out_valid(sv), .result(syndrome));
    fec_key key(.clk, .rst, .in_valid(sv), .syndromes(syndrome), .out_valid(kv),
        .locator, .evaluator, .degree, .failed(key_failed));
    fec_eval correct(.clk, .rst, .in_valid(kv), .locator, .evaluator,
        .out_valid(ev), .delta, .root_count, .failed);

    // Read the actual operands of all five lane-zero multipliers.
    wire [9:0] d = correct.gen_lane[0].lane.odd;
    wire [9:0] d3 = correct.gen_lane[0].lane.d3;
    wire [9:0] d15 = correct.gen_lane[0].lane.d15;
    wire [9:0] d255 = correct.gen_lane[0].lane.d255;
    wire [9:0] d511 = correct.gen_lane[0].lane.d511;
    wire [9:0] p3, p5, p17, p15, m3, m4;
    fec_pow3_wave c0(.clk, .data(d), .result(p3));
    fec_pow5_wave c1(.clk, .data(d3), .result(p5));
    fec_pow17_wave c2(.clk, .data(d15), .result(p17));
    fec_pow15_wave c3(.clk, .data(d), .result(p15));
    fec_mul2_wave c4(.clk, .data({correct.gen_lane[0].lane.m3.rhs, d255}), .result(m3));
    fec_mul2_wave c5(.clk, .data({correct.gen_lane[0].lane.m4.rhs, d511}), .result(m4));

    task automatic observe(input string tag, input int first, input logic [299:0] value);
        if (i >= first && i < first+cycles) begin
            if ($isunknown(value)) $fatal(1, "unknown %s at %0d", tag, i);
            $fdisplay(log_fd, "%s %0d %h", tag, i, value);
        end
    endtask

    initial begin
        fd = $fopen("../fec/products/products.hex", "r");
        log_fd = $fopen("products.log", "w");
        if (!fd || !log_fd || $fscanf(fd, "%d", cycles) != 1 || cycles != 136)
            $fatal(1, "missing product stream or log");
        for (i=0; i<cycles+155; i++) begin
            rst = i == 0;
            in_valid = i > 0 && i <= cycles;
            data = 0;
            if (in_valid && ($fscanf(fd, "%h", data) != 1 || $isunknown(data)))
                $fatal(1, "bad beat %0d", i);
            #750 clk = 1;
            #749;
            if (sv !== (i==70 || i==138) || kv !== (i==131 || i==199) ||
                    ev !== (i>=150 && i<150+cycles))
                $fatal(1, "stream timing at %0d", i);
            if (kv && (degree !== 15 || key_failed !== 0))
                $fatal(1, "unexpected degree at %0d", i);
            if (ev && failed !== 0)
                $fatal(1, "invalid root at %0d", i);

            // Keep records in (clock, tag) order for the independent checker.
            if (kv) observe("C", i, locator);
            observe("COUNT", 150, root_count);
            observe("D", 134, d);
            observe("D15", 140, d15);
            observe("D255", 143, d255);
            observe("D3", 137, d3);
            observe("D511", 146, d511);
            observe("FIX", 150, delta);
            observe("HIT", 149, correct.gen_lane[0].lane.hit);
            observe("M3", 145, m3);
            observe("M4", 148, m4);
            observe("MAG", 149, correct.gen_lane[0].lane.magnitude);
            observe("N", 134, correct.gen_lane[0].lane.omega);
            if (kv) observe("O", i, evaluator);
            observe("P15", 136, p15);
            observe("P17", 142, p17);
            observe("P3", 136, p3);
            observe("P5", 139, p5);
            if (sv) observe("S", i, syndrome);
            #1 clk = 0;
        end
        $fclose(fd);
        $fclose(log_fd);
        $display("PASS fec_products_tb cycles=%0d", cycles);
        $finish;
    end
endmodule
