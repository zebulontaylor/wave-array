`timescale 1ps/1fs

module key4_trial #(
    parameter integer SLOTS = 7,
    parameter integer COMPACT = 1,
    parameter integer PIPELINED = 0
)(
    input wire clk,
    input wire [84:0] stimulus,
    output wire [87:0] response,
    output wire complete
);
    wire rst = stimulus[84];
    wire out_ready = stimulus[82];
    wire in_ready, out_valid, last, failed, fault;
    wire [3:0] corrected;
    wire [79:0] result;
    fec_rx_key4 #(.SLOTS(SLOTS), .COMPACT(COMPACT), .PIPELINED(PIPELINED)) dut(
        .clk, .rst, .in_valid(stimulus[83]), .data(stimulus[79:0]), .in_ready,
        .out_valid, .out_ready, .result, .corrected, .failed, .last, .fault);
    assign response = {in_ready, out_valid && !rst,
                       out_valid && !rst ? {failed, corrected, last, result} : 86'd0};
    assign complete = !rst && out_valid && out_ready && last;
    always @(posedge clk) begin
        if (!rst && (fault !== 1'b0 || (last && !out_valid)))
            $fatal(1, "invalid queue or key admission");
    end
endmodule

module fec_rx_key4_tb;
    logic clk = 0;
    logic [84:0] s0, s1, s2;
    logic [87:0] e0, e1, e2;
    wire [87:0] r0, r1, r2;
    wire end0, end1, end2;
    int frames0, frames1, frames2, fd, log_fd, cycles;

    key4_trial #(.COMPACT(0)) full(clk, s0, r0, end0);
    key4_trial compact(clk, s1, r1, end1);
    key4_trial #(.SLOTS(8), .PIPELINED(1)) retimed(clk, s2, r2, end2);

    initial begin
        fd = $fopen("../fec/rx_key4/key4_rx.hex", "r");
        log_fd = $fopen("key4_rx.log", "w");
        if (!fd || !log_fd || $fscanf(fd, "%d", cycles) != 1 || cycles < 68)
            $fatal(1, "invalid four-context RX input");
        for (int i = 0; i < cycles; i++) begin
            if ($fscanf(fd, "%h %h %h %h %h %h", s0, s1, s2, e0, e1, e2) != 6 ||
                    $isunknown({s0,s1,s2,e0,e1,e2}) || (!i && !(s0[84] && s1[84] && s2[84])))
                $fatal(1, "invalid four-context RX row %0d", i);
            #749;
            $fdisplay(log_fd, "%0d %022h %022h %022h", i, r0, r1, r2);
            if ({r0,r1,r2} !== {e0,e1,e2})
                $fatal(1, "RX cycle %0d got %h %h %h expected %h %h %h", i,r0,r1,r2,e0,e1,e2);
            if (end0) frames0++;
            if (end1) frames1++;
            if (end2) frames2++;
            #1 clk = 1;
            #750 clk = 0;
        end
        if (!frames0 || frames1 != frames0 || frames2 != frames0 || r0[86] || r1[86] || r2[86])
            $fatal(1, "incomplete four-context RX");
        $fclose(fd);
        $fclose(log_fd);
        $display("PASS fec_rx_key4_tb frames=%0d", frames0);
        $finish;
    end
endmodule
