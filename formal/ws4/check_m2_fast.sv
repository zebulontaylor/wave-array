module check_m2_fast (
    input logic clk,
    input logic [15:0] w_in, a,
    input logic valid, first, last, reload
);
    logic [5:0] step = 0;
    always_ff @(posedge clk)
        step <= step + 1'b1;
    wire reset = step < 4;
    // The accumulators have no reset. Start a new matrix on the first
    // launch, then let all controls and operands vary independently.
    wire ok;
    check_m2_array #(.DOT_CYCLES(5)) dut (
        .clk(clk), .rst(reset), .w_load(reset || reload), .w_in(w_in),
        .a(a), .in_valid(step == 4 || (!reset && valid)), .in_first(step == 4 || first), .in_last(last), .ok(ok)
    );
    always_comb if (!reset) assert(ok);
endmodule
