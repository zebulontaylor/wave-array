module int8_fast_check (
    input logic clk, rst, valid, first, last,
    input logic signed [15:0] product_q,
    output wire done_ok, sum_ok
);
    wire [23:0] sum;
    wire done;
    int8_fast dut (.*);

    // A term sampled at n reaches the output just after edge n+12.
    wire signed [23:0] product = product_q;
    logic [23:0] terms [0:12];
    logic [12:0] starts, finishes, initialized;
    logic [23:0] previous;
    always_ff @(posedge clk) begin
        terms[0] <= valid ? product : '0;
        for (int i = 1; i < 13; i++)
            terms[i] <= terms[i-1];
        starts <= {starts[11:0], valid && first};
        finishes <= rst ? '0 : {finishes[11:0], valid && last};
        initialized <= rst ? '0 : {initialized[11:0], initialized[0] || (valid && first)};
        previous <= sum;
    end

    // The first term establishes the sum. Every later edge, including a
    // bubble, must extend the preceding result modulo 2^24.
    wire [23:0] expected = (starts[12] ? '0 : previous) + terms[12];
    assign sum_ok = !initialized[12] || sum == expected;
    assign done_ok = done == finishes[12];
endmodule
