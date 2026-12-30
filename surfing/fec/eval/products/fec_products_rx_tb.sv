`timescale 1ps/1fs

module fec_products_rx_tb;
    logic clk = 0, rst, in_valid;
    logic [79:0] data;
    wire in_ready, out_valid, failed, last;
    wire [79:0] result;
    wire [3:0] corrected;
    int fd, log_fd, cycles, period_ps, high_ps, extra, effective_start, fault_edge;
    int i, good, upset;

    fec_rx dut(.clk, .rst, .in_valid, .in_ready, .data, .out_valid, .out_ready(1'b1),
               .result, .corrected, .failed, .last);
    wire [9:0] d = dut.evaluate.gen_lane[0].lane.odd;
    wire [9:0] product = dut.evaluate.gen_lane[0].lane.effective;

    task automatic observe(input string tag, input int first, input logic [87:0] value);
        if (i >= first && i < first+204) begin
            if ($isunknown(value)) $fatal(1, "unknown %s at %0d", tag, i);
            $fdisplay(log_fd, "%s %0d %h", tag, i, value);
        end
    endtask

    initial begin
        fd = $fopen("../fec/products_path/products.hex", "r");
        log_fd = $fopen("products_rx.log", "w");
        if (!fd || !log_fd || $fscanf(fd, "%d %d %d %d %d %d %d %d",
                cycles, period_ps, high_ps, extra, effective_start, fault_edge, good, upset) != 8 ||
                fault_edge != effective_start+136 || (good ^ upset) != 1 || high_ps < 8 ||
                period_ps <= high_ps || cycles != 430+extra)
            $fatal(1, "missing or malformed decoder stimulus");
        #3000;
        for (i=0; i<cycles; i++) begin
            rst = i == 0;
            in_valid = i > 0 && i <= 204;
            data = 0;
            if (in_valid && ($fscanf(fd, "%h", data) != 1 || $isunknown(data)))
                $fatal(1, "invalid beat %0d", i);
            #(period_ps-high_ps-1);
            if (in_valid && in_ready !== 1) $fatal(1, "unexpected stall at %0d", i);
            #1 clk = 1;
            #2;
            // Corrupt only the accepted denominator product of the repeated
            // first word. Leave the pulse network, validity and root logic intact.
            if (i == fault_edge+1)
                release dut.evaluate.gen_lane[0].lane.effective;
            if (i == fault_edge) begin
                if (product !== good[9:0]) $fatal(1, "wrong pre-fault product");
                force dut.evaluate.gen_lane[0].lane.effective = upset[9:0];
            end
            #(high_ps-3);
            if (dut.delta_valid !== (i >= 150+extra && i < 354+extra) ||
                    out_valid !== (i >= 222+extra && i < 426+extra))
                $fatal(1, "decoder schedule mismatch at %0d", i);
            if (dut.delta_valid && dut.eval_failed !== 0)
                $fatal(1, "unexpected invalid root at %0d", i);
            observe("D", 134, d);
            observe("F", 150+extra, {dut.root_count, dut.delta});
            observe("P", effective_start, product);
            observe("R", 222+extra, {failed, corrected, last, result});
            #1 clk = 0;
        end
        $fclose(fd);
        $fclose(log_fd);
        $display("PASS fec_products_rx_tb cycles=%0d", cycles);
        $finish;
    end
endmodule
