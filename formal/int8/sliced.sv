module int8_sliced_check (
    input logic clk, rst, valid, first, last,
    input logic signed [15:0] product_q,
    output wire done_ok, sum_ok
);
    wire [31:0] sum;
    wire done;
    int8_sliced dut (.*);

    // A term sampled at n reaches the output just after edge n+7.
    wire signed [31:0] product = product_q;
    logic [31:0] terms [0:7];
    logic [7:0] starts, finishes, initialized;
    logic [31:0] previous;
    always_ff @(posedge clk) begin
        terms[0] <= valid ? product : '0;
        for (int i = 1; i < 8; i++)
            terms[i] <= terms[i-1];
        starts <= {starts[6:0], valid && first};
        finishes <= rst ? '0 : {finishes[6:0], valid && last};
        initialized <= rst ? '0 : {initialized[6:0], initialized[0] || (valid && first)};
        previous <= sum;
    end

    // The first term establishes the sum. Every later edge, including a
    // bubble, must extend the preceding result modulo 2^32.
    wire [31:0] expected = (starts[7] ? '0 : previous) + terms[7];
    assign sum_ok = !initialized[7] || sum == expected;
    assign done_ok = done == finishes[7];
endmodule
