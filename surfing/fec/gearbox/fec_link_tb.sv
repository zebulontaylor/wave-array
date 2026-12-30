`timescale 1ps/1fs
module fec_link_tb #(parameter integer STRIPED=0);
    logic clk = 0, rst, in_valid;
    logic [1279:0] data, error_mask;
    wire tx_valid, tx_last, out_valid, last, fault;
    wire [1279:0] tx_data, result;
    wire [15:0] corrected;
    wire [3:0] failed;
    int fd, trace_fd, cycles, frames;

    wire [1279:0] observed;
    generate
        if (STRIPED) begin : g_striped
            fec_link_striped dut(.*);
            assign observed = dut.channel;
        end else begin : g_banked
            fec_link dut(.*);
            assign observed = dut.channel;
        end
    endgenerate

    initial begin
        fd = $fopen("../fec/link/link.hex", "r");
        trace_fd = $fopen("link.log", "w");
        if (!fd || !trace_fd || $fscanf(fd, "%d", cycles) != 1 || cycles < 1)
            $fatal(1, "cannot open link fixture or trace");
        for (int i = 0; i < cycles; i++) begin
            if ($fscanf(fd, "%b %b %h %h", rst, in_valid, data, error_mask) != 4 ||
                $isunknown({rst, in_valid, data, error_mask}) || (!i && !rst))
                $fatal(1, "invalid link stimulus at %0d", i);
            #749;
            if (!rst && tx_valid)
                $fdisplay(trace_fd, "C %0d %h", i, observed);
            #1 clk = 1;
            #749;
            if (fault !== 1'b0 ||
                $isunknown({tx_valid, out_valid, tx_last, last}) ||
                (rst && (tx_valid || out_valid)) || (tx_last && !tx_valid) ||
                (last && !out_valid))
                $fatal(1, "link control error at %0d", i);
            if (tx_valid) begin
                if ($isunknown(tx_data)) $fatal(1, "unknown transmit data at %0d", i);
                $fdisplay(trace_fd, "T %0d %b %h", i, tx_last, tx_data);
            end
            if (rst) frames = 0;
            if (out_valid) begin
                if ($isunknown({result, corrected, failed}))
                    $fatal(1, "unknown receive data at %0d", i);
                $fdisplay(trace_fd, "R %0d %b %h %h %h", i, last, corrected, failed, result);
                if (last) frames++;
            end
            #1 clk = 0;
        end
        if (!frames || tx_valid || out_valid)
            $fatal(1, "missing output or incomplete drain");
        $fclose(fd);
        $fclose(trace_fd);
        if (STRIPED)
            $display("PASS fec_striped_tb frames=%0d", frames);
        else
            $display("PASS fec_link_tb frames=%0d", frames);
        $finish;
    end
endmodule

module fec_striped_tb;
    fec_link_tb #(.STRIPED(1)) bench();
endmodule
