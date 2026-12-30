// Prove the control under arbitrary root masks. The Chien scanner
// presents contiguous windows, but the occupancy bound allows gaps.
reg started = 0;
always @(posedge clk) begin
    if (rst)
        started <= 1;
    if (started && !rst) begin
        assert(row <= 16);
        assert(output_row <= 16);
        assert(base <= used);
        if (done[1])
            assert(left == 0);
        if (window == 0)
            assert(base == 0);
        if (row == 0)
            assert(used == base);
        if (in_valid && overflow)
            assert(next_used == 15);
    end
end
