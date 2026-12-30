// Polynomial-basis product modulo x^10 + x^3 + 1.
module fec_key_mul (
    input  wire [9:0] a, b,
    output wire [9:0] y
);
    wire [18:0] row [0:9];
    wire [18:0] p;
    for (genvar j = 0; j < 10; j++) begin : partial
        assign row[j] = ({9'b0, a} << j) & {19{b[j]}};
    end
    for (genvar i = 0; i < 19; i++) begin : coefficient
        wire [9:0] column;
        for (genvar j = 0; j < 10; j++) begin : term
            assign column[j] = row[j][i];
        end
        assign p[i] = ^column;
    end

    // Degrees 17 and 18 still overflow after the first reduction.
    assign y = p[9:0] ^ {1'b0, p[18:10]} ^ {p[16:10], 3'b0}
             ^ {8'b0, p[18:17]} ^ {5'b0, p[18:17], 3'b0};
endmodule

// Inversionless Berlekamp-Massey. An idle request at edge n produces
// out_valid just after edge n+60. The next request can arrive at n+61.
// Each bus packs the coefficient of z^i in bits 10*i +: 10.
module fec_key (
    input  wire clk, rst, in_valid,
    input  wire [299:0] syndromes,
    output reg  out_valid,
    output wire [159:0] locator,
    output wire [149:0] evaluator,
    output reg  [4:0] degree,
    output reg  failed
);
    // Keep C and S*C mod z^15 together. Both transform linearly, including
    // the common scale that cancels in the Forney division.
    reg [309:0] state, delayed, base_product;
    reg [449:0] samples;
    reg [9:0] scale, delta;
    reg [4:0] round_idx;
    reg busy, update;
    assign locator = state[159:0];
    assign evaluator = state[309:160];

    function automatic [309:0] times_z(input [309:0] pair);
        times_z = {pair[299:160], 10'b0, pair[149:0], 10'b0};
    endfunction

    // The window supplies S[n-i], with zero padding before S[0].
    wire [9:0] term [0:15];
    wire [9:0] discrepancy;
    for (genvar i = 0; i < 16; i++) begin : dot
        fec_key_mul multiply (
            .a(locator[10*i +: 10]), .b(samples[150-10*i +: 10]), .y(term[i]));
    end
    for (genvar j = 0; j < 10; j++) begin : sum
        wire [15:0] column;
        for (genvar i = 0; i < 16; i++) begin : operand
            assign column[i] = term[i][j];
        end
        assign discrepancy[j] = ^column;
    end

    // Share the same bank between scale*C and delta*z^m*B.
    wire [309:0] argument = update ? delayed : state;
    wire [9:0] factor = update ? delta : scale;
    wire [309:0] product;
    for (genvar i = 0; i < 31; i++) begin : saxpy
        fec_key_mul multiply (
            .a(argument[10*i +: 10]), .b(factor), .y(product[10*i +: 10]));
    end
    wire [309:0] initial_pair = {syndromes[149:0], 160'd1};
    wire promote = (delta != 0) && ({degree, 1'b0} <= {1'b0, round_idx});
    wire [4:0] new_degree = round_idx + 5'd1 - degree;

    always @(posedge clk) begin
        out_valid <= 0;
        if (rst) begin
            busy <= 0;
            update <= 0;
        end else if (!busy) begin
            if (in_valid) begin
                busy <= 1;
                round_idx <= 0;
                samples <= {syndromes, 150'b0};
                state <= initial_pair;
                delayed <= times_z(initial_pair);
                scale <= 1;
                degree <= 0;
                failed <= 0;
            end
        end else if (!update) begin
            delta <= discrepancy;
            base_product <= product;
            update <= 1;
        end else begin
            update <= 0;
            state <= base_product ^ product;
            samples <= samples >> 10;
            if (promote) begin
                delayed <= times_z(state);
                scale <= delta;
                degree <= new_degree;
                // Once L exceeds 15, 2*L exceeds every remaining index.
                failed <= new_degree > 15;
            end else begin
                delayed <= times_z(delayed);
            end
            if (round_idx == 29) begin
                busy <= 0;
                out_valid <= 1;
            end else begin
                round_idx <= round_idx + 1'b1;
            end
        end
    end
endmodule
