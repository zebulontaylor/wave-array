// Independent serial allocation of each asserted input lane.
module rank_check(input wire [7:0] hit, input wire [3:0] used, base);
    wire [119:0] select;
    wire [3:0] count, next_used, fill;
    wire overflow;
    fec_sparse_rank dut(.hit, .used, .base, .select, .count, .next_used, .fill, .overflow);

    reg [119:0] expected;
    integer cursor, lane;
    always @* begin
        assume(base <= used);
        cursor = used;
        expected = 0;
        for (lane = 0; lane < 8; lane = lane+1) begin
            if (hit[lane]) begin
                if (cursor < 15)
                    expected[(cursor-base)*8 + lane] = 1;
                cursor = cursor + 1;
            end
        end
        assert(select == expected);
        assert(overflow == (cursor > 15));
        assert(count == cursor-used);
        assert(next_used == (cursor > 15 ? 15 : cursor));
        assert(fill == next_used-base);
    end
endmodule
