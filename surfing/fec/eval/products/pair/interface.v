// A representative bit slice. The select port carries a local copy of clk.
// The pulse macro is external, with input drive and output q.
module pair_io(input wire clk, fast, sel, a, b, q, output wire drive, even, odd);
    wire x, y, z, h, p, m;
    sky130_fd_sc_hd__dfxtp_1 a0(.CLK(clk),.D(a),.Q(x));
    sky130_fd_sc_hd__dfxtp_1 b0(.CLK(clk),.D(b),.Q(y));
    sky130_fd_sc_hd__dfrtn_1 b1(.CLK_N(clk),.D(y),.Q(z),.RESET_B(1'b1));
    sky130_fd_sc_hd__mux2_4 mux(.A0(x),.A1(z),.S(sel),.X(m));
    sky130_fd_sc_hd__dfxtp_4 launch(.CLK(fast),.D(m),.Q(p));
    sky130_fd_sc_hd__clkbuf_4 driver(.A(p),.X(drive));
    sky130_fd_sc_hd__dfrtn_1 r0(.CLK_N(clk),.D(q),.Q(h),.RESET_B(1'b1));
    sky130_fd_sc_hd__dfxtp_1 r1(.CLK(clk),.D(q),.Q(odd));
    sky130_fd_sc_hd__dfxtp_1 p0(.CLK(clk),.D(h),.Q(even));
endmodule
