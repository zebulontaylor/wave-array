// Four independent folds use the existing eight-symbol XOR trees.
// For root r, stripe s contributes its fold times alpha^(8*(3-s)*r).
module fec_stripe_syndrome(
    input wire clk, rst, in_valid,
    input wire [319:0] data,
    output reg out_valid,
    output reg [299:0] result
);
    reg [1:0] pending;
    reg [4:0] row;
    reg sum_valid, done;
    reg [1199:0] state, weighted;
    wire [1199:0] terms;
    genvar s;
    generate
        for (s=0; s<4; s=s+1) begin : g_stripe
            wire [299:0] partial, shifted;
            fec8x30_wave kernel(.clk(clk), .data(data[80*s +: 80]), .result(partial));
            fec_syn_stride advance(.data(state[300*s +: 300]), .result(shifted));
            always @(posedge clk)
                if (pending[1])
                    state[300*s +: 300] <= row == 0 ? partial : partial ^ shifted;
        end
    endgenerate
    fec_syn_weight join_terms(.data(state), .result(terms));

    always @(posedge clk) begin
        if (rst) begin
            row <= 0;
            pending <= 0;
            done <= 0;
            sum_valid <= 0;
            out_valid <= 0;
        end else begin
            pending <= {pending[0], in_valid};
            if (pending[1])
                row <= row == 16 ? 0 : row + 1'b1;
            done <= pending[1] && row == 16;
            sum_valid <= done;
            out_valid <= sum_valid;
        end
        weighted <= terms;
        result <= weighted[299:0] ^ weighted[599:300] ^ weighted[899:600] ^ weighted[1199:900];
    end
endmodule

// Each stripe reuses the eight-position Chien map and Forney lanes.
// The four offsets make the 32 consecutive locations of one input row.
module fec_stripe_eval(
    input wire clk, rst, in_valid,
    input wire [309:0] coefficients,
    output wire out_valid,
    output wire [319:0] delta,
    output wire [5:0] root_count,
    output reg failed
);
    wire [1239:0] first;
    wire [31:0] roots, invalid;
    reg [3:0] count [0:3];
    reg [4:0] left;
    reg [17:0] valid;
    fec_eval_start start(.data(coefficients), .result(first));
    genvar s, j;
    generate
        for (s=0; s<4; s=s+1) begin : g_stripe
            reg [309:0] state;
            wire [309:0] advanced;
            wire [239:0] values;
            fec_eval_stride advance(.data(state), .result(advanced));
            fec_chien_wave kernel(.clk(clk), .data(state), .result(values));
            always @(posedge clk) begin
                state <= in_valid ? first[310*s +: 310] : advanced;
                count[s] <= roots[8*s] + roots[8*s+1] + roots[8*s+2] + roots[8*s+3]
                          + roots[8*s+4] + roots[8*s+5] + roots[8*s+6] + roots[8*s+7];
            end
            for (j=0; j<8; j=j+1) begin : g_position
                wire [9:0] magnitude;
                reg [9:0] correction;
                fec_eval_lane lane(.clk(clk), .even(values[30*j +: 10]),
                    .odd(values[30*j+10 +: 10]), .omega(values[30*j+20 +: 10]),
                    .hit(roots[8*s+j]), .bad(invalid[8*s+j]), .magnitude(magnitude));
                always @(posedge clk)
                    correction <= roots[8*s+j] ? magnitude : 10'b0;
                assign delta[80*s+10*j +: 10] = correction;
            end
        end
    endgenerate

    always @(posedge clk) begin
        if (rst) begin
            left <= 0;
            valid <= 0;
        end else begin
            if (in_valid)
                left <= 17;
            else if (left != 0)
                left <= left - 1'b1;
            valid <= {valid[16:0], left != 0};
        end
        failed <= |invalid;
    end
    assign out_valid = valid[17];
    assign root_count = count[0] + count[1] + count[2] + count[3];
endmodule

// A key solver takes 60 cycles and accepts again at +61. Stagger four
// copies by one codeword each. The next job for a copy is at least 68
// ticks later, even when all four codewords have 15 bad symbols.
module fec_stripe_key(
    input wire clk, rst, in_valid,
    input wire [299:0] syndromes,
    output wire out_valid, failed,
    output wire [4:0] degree,
    output wire [309:0] coefficients
);
    reg [1:0] bank;
    wire [3:0] valid;
    wire [315:0] key [0:3];
    always @(posedge clk)
        if (rst) bank <= 0;
        else if (in_valid) bank <= bank + 1'b1;

    genvar b;
    generate
        for (b=0; b<4; b=b+1) begin : g_key
            wire bad;
            wire [4:0] size;
            wire [159:0] locator;
            wire [149:0] evaluator;
            fec_key solver(.clk(clk), .rst(rst), .in_valid(in_valid && bank == b),
                .syndromes(syndromes), .out_valid(valid[b]), .degree(size),
                .locator(locator), .evaluator(evaluator), .failed(bad));
            assign key[b] = valid[b] ? {bad, size, evaluator, locator} : 316'd0;
        end
    endgenerate
    assign out_valid = |valid;
    assign {failed, degree, coefficients} = key[0] | key[1] | key[2] | key[3];
endmodule

// Accept 17 rows per word. No backpressure on either side. The full
// verification pass finishes before the first corrected row is released.
module fec_rx_striped(
    input wire clk, rst, in_valid,
    input wire [319:0] data,
    output reg out_valid, last,
    output wire [319:0] result,
    output reg [3:0] corrected,
    output reg failed, fault
);
    wire [299:0] syndrome, delta_syndrome;
    wire [309:0] coefficients;
    wire [4:0] degree;
    wire [319:0] delta;
    wire [5:0] root_count;
    wire syndrome_valid, key_valid, key_failed, delta_valid, eval_failed, verified;
    wire invalid_key = key_failed || degree > 15 || coefficients[9:0] == 0;

    fec_stripe_syndrome check_input(
        .clk(clk), .rst(rst), .in_valid(in_valid), .data(data),
        .out_valid(syndrome_valid), .result(syndrome));
    fec_stripe_key keys(
        .clk(clk), .rst(rst), .in_valid(syndrome_valid), .syndromes(syndrome),
        .out_valid(key_valid), .failed(key_failed), .degree(degree), .coefficients(coefficients));
    fec_stripe_eval evaluate(
        .clk(clk), .rst(rst), .in_valid(key_valid),
        .coefficients(invalid_key ? 310'd1 : coefficients),
        .out_valid(delta_valid), .delta(delta), .root_count(root_count), .failed(eval_failed));
    fec_stripe_syndrome check_delta(
        .clk(clk), .rst(rst), .in_valid(delta_valid), .data(delta),
        .out_valid(verified), .result(delta_syndrome));

    function automatic [3:0] advance(input [3:0] slot);
        advance = slot == 8 ? 0 : slot + 1'b1;
    endfunction

    // Each stage retires in order, so slot indices need no associative lookup.
    reg [3:0] syn_slot, key_slot, delta_slot, verify_slot;
    reg [299:0] expected [0:8];
    reg [4:0] degrees [0:8];
    reg bad_key [0:8];
    reg bad_roots [0:8];
    reg reject [0:8];
    reg [4:0] delta_row;
    reg [9:0] roots;
    reg bad_eval;
    wire [9:0] total = roots + {4'b0, root_count};
    always @(posedge clk) begin
        if (rst) begin
            syn_slot <= 0;
            key_slot <= 0;
            delta_slot <= 0;
            verify_slot <= 0;
            delta_row <= 0;
            roots <= 0;
            bad_eval <= 0;
        end else begin
            if (syndrome_valid) begin
                expected[syn_slot] <= syndrome;
                syn_slot <= advance(syn_slot);
            end
            if (key_valid) begin
                degrees[key_slot] <= degree;
                bad_key[key_slot] <= invalid_key;
                key_slot <= advance(key_slot);
            end
            if (delta_valid) begin
                if (delta_row == 16) begin
                    bad_roots[delta_slot] <= bad_eval || eval_failed ||
                        total != {5'b0, degrees[delta_slot]};
                    delta_slot <= advance(delta_slot);
                    roots <= 0;
                    bad_eval <= 0;
                    delta_row <= 0;
                end else begin
                    roots <= total;
                    bad_eval <= bad_eval || eval_failed;
                    delta_row <= delta_row + 1'b1;
                end
            end
            if (verified) begin
                reject[verify_slot] <= bad_key[verify_slot] || bad_roots[verify_slot] ||
                    expected[verify_slot] != delta_syndrome;
                verify_slot <= advance(verify_slot);
            end
        end
    end

    // Hold each word from its first transfer through its last output.
    // The 140-tick lifetime needs nine slots at one word every 17 ticks.
    reg [319:0] received [0:152];
    reg [319:0] masks [0:152];
    reg [319:0] original_q, mask_q;
    reg [7:0] write_addr, mask_addr, read_addr;
    reg [4:0] input_row, read_row;
    reg [3:0] read_slot, reserved;
    reg active;
    wire reserve = in_valid && input_row == 0;
    wire finishing = active && read_row == 16;
    wire retire = out_valid && last;
    assign result = original_q ^ (failed ? 320'd0 : mask_q);

    always @(posedge clk) begin
        if (rst) begin
            write_addr <= 0;
            mask_addr <= 0;
            read_addr <= 0;
            input_row <= 0;
            read_row <= 0;
            read_slot <= 0;
            reserved <= 0;
            active <= 0;
            out_valid <= 0;
            last <= 0;
            fault <= 0;
        end else begin
            if (reserve != retire)
                reserved <= reserve ? reserved + 1'b1 : reserved - 1'b1;
            if ((reserve && reserved == 9 && !retire) || (retire && reserved == 0) ||
                    (verified && active && !finishing))
                fault <= 1;
            if (in_valid) begin
                received[write_addr] <= data;
                write_addr <= write_addr == 152 ? 0 : write_addr + 1'b1;
                input_row <= input_row == 16 ? 0 : input_row + 1'b1;
            end
            if (delta_valid) begin
                masks[mask_addr] <= delta;
                mask_addr <= mask_addr == 152 ? 0 : mask_addr + 1'b1;
            end
            // Verification of the next word can coincide with the last read.
            if (verified)
                active <= 1;
            else if (finishing)
                active <= 0;
            out_valid <= active;
            last <= finishing;
            if (active) begin
                original_q <= received[read_addr];
                mask_q <= masks[read_addr];
                read_addr <= read_addr == 152 ? 0 : read_addr + 1'b1;
                read_row <= finishing ? 0 : read_row + 1'b1;
                failed <= reject[read_slot];
                corrected <= reject[read_slot] ? 0 : degrees[read_slot][3:0];
                if (finishing)
                    read_slot <= advance(read_slot);
            end
        end
    end
endmodule

module fec_link_striped(
    input wire clk, rst, in_valid,
    input wire [1279:0] data, error_mask,
    output wire tx_valid, tx_last,
    output wire [1279:0] tx_data,
    output wire out_valid, last,
    output wire [1279:0] result,
    output wire [15:0] corrected,
    output wire [3:0] failed,
    output wire fault
);
    wire tx_fault;
    wire [3:0] valid, final_row, rx_fault;
    wire [1279:0] channel = tx_data ^ error_mask;
    fec_codec_bank tx(
        .clk(clk), .rst(rst), .in_valid(in_valid), .data(data),
        .out_valid(tx_valid), .last(tx_last), .result(tx_data),
        .corrected(), .failed(), .fault(tx_fault));

    genvar c;
    generate
        for (c=0; c<4; c=c+1) begin : g_word
            fec_rx_striped rx(
                .clk(clk), .rst(rst), .in_valid(tx_valid), .data(channel[320*c +: 320]),
                .out_valid(valid[c]), .last(final_row[c]), .result(result[320*c +: 320]),
                .corrected(corrected[4*c +: 4]), .failed(failed[c]), .fault(rx_fault[c]));
        end
    endgenerate
    assign out_valid = &valid;
    assign last = &final_row;
    assign fault = tx_fault || (|rx_fault) || ((|valid) && !out_valid) || ((|final_row) && !last);
endmodule
