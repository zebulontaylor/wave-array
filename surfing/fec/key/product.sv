// Independent shift-and-add reference. Each step folds the single
// leading coefficient by x^10 = x^3 + 1 before adding the next bit.
module product_check (
    input wire [9:0] a, b,
    output wire mismatch
);
    wire [9:0] dut;
    fec_key_mul multiplier (.a(a), .b(b), .y(dut));
    wire [9:0] acc [0:10];
    assign acc[0] = 0;
    for (genvar i = 0; i < 10; i++) begin : bit_step
        assign acc[i+1] = {acc[i][8:0], 1'b0} ^
            (acc[i][9] ? 10'h009 : 10'd0) ^ (b[9-i] ? a : 10'd0);
    end
    assign mismatch = dut != acc[10];
endmodule
