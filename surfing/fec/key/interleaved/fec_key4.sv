// One half-step enters each cycle. The raw product and modular fold
// occupy different stages to shorten the multiplication recurrence.
module fec_key4_product (
    input wire [9:0] a, b,
    output wire [18:0] p
);
    wire [18:0] row [0:9];
    for (genvar i = 0; i < 10; i++) begin : partial
        assign row[i] = ({9'b0,a} << i) & {19{b[i]}};
    end
    for (genvar j = 0; j < 19; j++) begin : column
        wire [9:0] terms;
        for (genvar i = 0; i < 10; i++) begin : collect
            assign terms[i] = row[i][j];
        end
        assign p[j] = ^terms;
    end
endmodule

// Four rotating contexts share a 31-product bank and one discrepancy dot
// product. Accept at n, report after n+240. A valid input must remain
// stable until in_ready is high. Reset cancels all outstanding requests.
module fec_key4 (
    input  wire clk, rst, in_valid,
    input  wire [299:0] syndromes,
    input  wire [7:0] in_tag,
    output wire in_ready, out_valid,
    output reg  [7:0] out_tag,
    output wire [159:0] locator,
    output wire [149:0] evaluator,
    output reg  [4:0] degree,
    output wire failed
);
    function automatic [9:0] fold(input [18:0] p);
        fold = p[9:0] ^ {1'b0,p[18:10]} ^ {p[16:10],3'b0}
             ^ {8'b0,p[18:17]} ^ {5'b0,p[18:17],3'b0};
    endfunction

    function automatic [309:0] times_z(input [309:0] pair);
        times_z = {pair[299:160],10'b0,pair[149:0],10'b0};
    endfunction

    // Route successive accepts to successive phases, even when 68 clocks
    // between words always selects the same phase of the four-cycle loop.
    // A launch lockout shift register keeps ready off the counter path.
    reg [66:0] occupied;
    reg available;
    reg [1:0] phase, next_slot, skew;
    reg [3:0] launch;
    reg [299:0] pending;
    reg [7:0] pending_tag;
    wire [1:0] offset = next_slot - phase;
    assign in_ready = !rst && available;
    wire accept = in_ready && in_valid;
    always @(posedge clk) begin
        if (rst) begin
            phase <= 0;
            next_slot <= 0;
            launch <= 0;
            available <= 1;
            occupied <= 0;
        end else begin
            phase <= phase + 1'b1;
            occupied <= {occupied[65:0],accept};
            available <= occupied[66] || (available && !in_valid);
            if (accept) begin
                pending <= syndromes;
                pending_tag <= in_tag;
                skew <= offset;
                next_slot <= next_slot + 1'b1;
                launch <= 4'b0001 << offset;
            end else begin
                launch <= launch >> 1;
            end
        end
    end

    // s0 is a full recurrence state. The other stages carry only live data.
    reg [309:0] state0, state1, state3, aux0, aux1, aux2, aux3;
    reg [309:0] base0, hold1, hold2, product3, argument1;
    reg [449:0] samples0, samples1, samples2, samples3;
    reg [9:0] scale0, scale1, scale2, scale3, factor1, delta0, delta1;
    reg [4:0] deg0, deg1, deg2, deg3, round0, round1, round2, round3;
    // Track n-L as spare. An update increments it, then exchanges
    // L and the incremented spare on promotion. This computes n+1-L
    // without subtracting on the discrepancy decision path.
    reg [4:0] spare0, spare1, spare2, spare3;
    reg eligible0, eligible3;
    reg update0, update1, update2, update3, promote1;
    reg [9:0] tag0, tag1, tag2, tag3;
    reg valid0, valid1, valid2, valid3, finish1, finish2, finish3;

    // Stage 1 starts the discrepancy. It also selects the arguments for
    // the shared bank, so no multiplier follows a phase mux in this stage.
    wire [18:0] dot [0:15];
    reg [18:0] dot1 [0:15];
    for (genvar i = 0; i < 16; i++) begin : discrepancy
        fec_key4_product mul (.a(state0[10*i +: 10]),
                              .b(samples0[150-10*i +: 10]), .p(dot[i]));
        always @(posedge clk) dot1[i] <= dot[i];
    end
    always @(posedge clk) begin
        argument1 <= update0 ? aux0 : state0;
        factor1 <= update0 ? delta0 : scale0;
        hold1 <= update0 ? base0 : state0;
        state1 <= state0;
        aux1 <= aux0;
        samples1 <= update0 ? samples0 >> 10 : samples0;
        promote1 <= update0 && (delta0 != 0) && eligible0;
        delta1 <= delta0;
        scale1 <= scale0;
        deg1 <= deg0;
        spare1 <= spare0 + update0;
        round1 <= round0 + update0;
        update1 <= update0;
        tag1 <= tag0;
    end

    // Stage 2 computes 31 polynomial products before reduction. XOR
    // commutes with modular reduction, so the dot needs just one fold.
    reg [18:0] dot2 [0:3];
    for (genvar i = 0; i < 4; i++) begin : group
        always @(posedge clk)
            dot2[i] <= dot1[4*i] ^ dot1[4*i+1] ^ dot1[4*i+2] ^ dot1[4*i+3];
    end
    reg [18:0] raw2 [0:30];
    wire [309:0] reduced;
    for (genvar i = 0; i < 31; i++) begin : bank
        wire [18:0] raw;
        fec_key4_product mul (.a(argument1[10*i +: 10]), .b(factor1), .p(raw));
        always @(posedge clk) raw2[i] <= raw;
        assign reduced[10*i +: 10] = fold(raw2[i]);
    end
    always @(posedge clk) begin
        hold2 <= hold1;
        aux2 <= promote1 ? state1 : aux1;
        samples2 <= samples1;
        scale2 <= promote1 ? delta1 : scale1;
        deg2 <= promote1 ? spare1 : deg1;
        spare2 <= promote1 ? deg1 : spare1;
        round2 <= round1;
        update2 <= update1;
        tag2 <= tag1;
    end

    // Stage 3 finishes the update or saves scale*C for the next half.
    reg [18:0] dot3;
    always @(posedge clk) begin
        dot3 <= dot2[0] ^ dot2[1] ^ dot2[2] ^ dot2[3];
        product3 <= reduced;
        state3 <= hold2 ^ (update2 ? reduced : 310'b0);
        aux3 <= update2 ? times_z(aux2) : aux2;
        samples3 <= samples2;
        scale3 <= scale2;
        deg3 <= deg2;
        spare3 <= spare2;
        eligible3 <= spare2 >= deg2;
        round3 <= round2;
        update3 <= !update2;
        tag3 <= tag2;
    end

    // Stage 4 closes the loop or replaces a free context. The first
    // discrepancy is S[0] because C=1. Enter at the first update with
    // b*C and its evaluator already known, saving one full rotation.
    wire [309:0] initial_pair = {pending[149:0], 160'd1};
    always @(posedge clk) begin
        state0 <= launch[0] ? initial_pair : state3;
        base0 <= launch[0] ? initial_pair : product3;
        aux0 <= launch[0] ? times_z(initial_pair) : aux3;
        samples0 <= launch[0] ? {pending,150'd0} : samples3;
        delta0 <= launch[0] ? pending[9:0] : fold(dot3);
        scale0 <= launch[0] ? 10'd1 : scale3;
        deg0 <= launch[0] ? 0 : deg3;
        spare0 <= launch[0] ? 0 : spare3;
        eligible0 <= launch[0] || eligible3;
        round0 <= launch[0] ? 0 : round3;
        update0 <= launch[0] || update3;
        tag0 <= launch[0] ? {skew,pending_tag} : tag3;
    end

    // The next result cannot arrive for at least 65 clocks. A single
    // holding register covers the complementary 3..0 clocks of deskew.
    reg [3:0] done;
    reg [309:0] result;
    assign out_valid = done[0];
    assign locator = result[159:0];
    assign evaluator = result[309:160];
    assign failed = degree[4];
    always @(posedge clk) begin
        if (rst) begin
            valid0 <= 0;
            valid1 <= 0;
            valid2 <= 0;
            valid3 <= 0;
            finish1 <= 0;
            finish2 <= 0;
            finish3 <= 0;
            done <= 0;
        end else begin
            valid0 <= launch[0] || (valid3 && !finish3);
            valid1 <= valid0;
            valid2 <= valid1;
            valid3 <= valid2;
            finish1 <= valid0 && update0 && (round0 == 29);
            finish2 <= finish1;
            finish3 <= finish2;
            done <= finish3 ? (4'b1000 >> tag3[9:8]) : done >> 1;
        end
        if (finish3) begin
            result <= state3;
            degree <= deg3;
            out_tag <= tag3[7:0];
        end
    end
endmodule
