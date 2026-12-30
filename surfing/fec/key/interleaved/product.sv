// Reconnect one actual raw product to the polynomial fold across the
// pipeline cut. The single-context multiplier is checked by ../product.ys.
module key4_product_check (
    input wire [9:0] a, b,
    output wire mismatch
);
    wire [9:0] reference;
    wire [18:0] raw;
    wire [309:0] reduced;
    fec_key_mul spec (.a, .b, .y(reference));
    fec_key4_product partial (.a, .b, .p(raw));
    fec_key4 cut (.clk(1'b0), .rst(1'b0), .in_valid(1'b0),
                  .syndromes(300'b0), .in_tag(8'b0),
                  .isolated(raw), .reduced);
    assign mismatch = reduced[9:0] != reference;
endmodule
