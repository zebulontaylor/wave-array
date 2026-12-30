// One RS(544,514) decoder. Every 68 input transfers form a codeword.
// The low ten bits carry the first symbol of a beat.
module fec_rx #(
    parameter integer PIPELINED = 0,
    parameter integer SYNDROME_LATENCY = 1,
    parameter integer EVAL_LATENCY = 1
)(
    input  wire clk, rst,
    input  wire in_valid,
    input  wire [79:0] data,
    output wire in_ready,
    output wire out_valid,
    input  wire out_ready,
    output wire [79:0] result,
    output reg  [3:0] corrected,
    output reg  failed,
    output wire last
);
    wire take = in_valid && in_ready;
    wire syndrome_valid, key_valid, delta_valid, verified;
    wire [299:0] syndrome, delta_syndrome;
    wire [159:0] locator;
    wire [149:0] evaluator;
    wire [4:0] degree;
    wire key_failed, eval_failed;
    wire [79:0] delta;
    wire [3:0] root_count;

    fec_stream #(.PIPELINED(PIPELINED), .WAVE_LATENCY(SYNDROME_LATENCY)) check_input (
        .clk(clk), .rst(rst), .in_valid(take), .data(data),
        .out_valid(syndrome_valid), .result(syndrome));
    fec_key key_solver (
        .clk(clk), .rst(rst), .in_valid(syndrome_valid), .syndromes(syndrome),
        .out_valid(key_valid), .locator(locator), .evaluator(evaluator),
        .degree(degree), .failed(key_failed));

    // Keep the same schedule even for a failed key. A constant locator
    // makes its evaluation independent of the solver's discarded outputs.
    fec_eval #(.PIPELINED(PIPELINED), .WAVE_LATENCY(EVAL_LATENCY)) evaluate (
        .clk(clk), .rst(rst), .in_valid(key_valid),
        .locator(key_failed ? 160'd1 : locator),
        .evaluator(key_failed ? 150'd0 : evaluator),
        .out_valid(delta_valid), .delta(delta), .root_count(root_count),
        .failed(eval_failed));

    // S(received ^ delta) = 0 iff S(received) = S(delta).
    fec_stream #(.PIPELINED(PIPELINED), .WAVE_LATENCY(SYNDROME_LATENCY)) check_correction (
        .clk(clk), .rst(rst), .in_valid(delta_valid), .data(delta),
        .out_valid(verified), .result(delta_syndrome));

    // All stages preserve frame order, including failures. Each producer
    // advances its slot once per codeword, ignoring input gaps.
    function automatic [2:0] next_slot(input [2:0] slot);
        next_slot = slot == 4 ? 0 : slot + 1'b1;
    endfunction
    reg [2:0] syndrome_slot, key_slot, delta_slot, verify_slot, read_slot;
    reg [299:0] received_syndrome [0:4];
    reg [4:0] expected [0:4];
    reg bad_key [0:4];
    reg bad_roots [0:4];
    reg reject [0:4];

    reg [6:0] delta_beat;
    reg [9:0] roots;
    reg bad_eval;
    wire [9:0] total_roots = roots + {6'd0, root_count};

    always @(posedge clk) begin
        if (rst) begin
            syndrome_slot <= 0;
            key_slot <= 0;
            delta_slot <= 0;
            verify_slot <= 0;
            delta_beat <= 0;
            roots <= 0;
            bad_eval <= 0;
        end else begin
            if (syndrome_valid) begin
                received_syndrome[syndrome_slot] <= syndrome;
                syndrome_slot <= next_slot(syndrome_slot);
            end
            if (key_valid) begin
                expected[key_slot] <= degree;
                bad_key[key_slot] <= key_failed || degree > 15 || locator[9:0] == 0;
                key_slot <= next_slot(key_slot);
            end
            if (delta_valid) begin
                if (delta_beat == 67) begin
                    bad_roots[delta_slot] <= bad_eval || eval_failed ||
                        total_roots != {5'd0, expected[delta_slot]};
                    delta_slot <= next_slot(delta_slot);
                    delta_beat <= 0;
                    roots <= 0;
                    bad_eval <= 0;
                end else begin
                    delta_beat <= delta_beat + 1'b1;
                    roots <= total_roots;
                    bad_eval <= bad_eval || eval_failed;
                end
            end
            if (verified) begin
                reject[verify_slot] <= bad_key[verify_slot] || bad_roots[verify_slot] ||
                    received_syndrome[verify_slot] != delta_syndrome;
                verify_slot <= next_slot(verify_slot);
            end
        end
    end

    wire fetch, fetch_last;
    fec_rx_queue queue (
        .clk(clk), .rst(rst), .in_valid(in_valid), .in_ready(in_ready),
        .verified(verified), .out_valid(out_valid), .out_ready(out_ready),
        .last(last), .fetch(fetch), .fetch_last(fetch_last));

    // One synchronous read and one write per bank. Acceptance of the
    // last output beat releases the slot for reuse on the same edge.
    reg [79:0] received [0:339];
    reg [79:0] masks [0:339];
    reg [8:0] write_addr, mask_addr, read_addr;
    reg [79:0] received_q, mask_q;
    assign result = received_q ^ (failed ? 80'd0 : mask_q);

    function automatic [8:0] advance(input [8:0] addr);
        advance = addr == 339 ? 0 : addr + 1'b1;
    endfunction

    always @(posedge clk) begin
        if (rst) begin
            write_addr <= 0;
            mask_addr <= 0;
            read_addr <= 0;
            read_slot <= 0;
        end else begin
            if (take) begin
                received[write_addr] <= data;
                write_addr <= advance(write_addr);
            end
            if (delta_valid) begin
                masks[mask_addr] <= delta;
                mask_addr <= advance(mask_addr);
            end
            if (fetch) begin
                received_q <= received[read_addr];
                mask_q <= masks[read_addr];
                read_addr <= advance(read_addr);
                failed <= reject[read_slot];
                corrected <= reject[read_slot] ? 0 : expected[read_slot][3:0];
                if (fetch_last)
                    read_slot <= next_slot(read_slot);
            end
        end
    end
endmodule

// Reserve a whole slot before accepting its first beat. The solver and
// evaluation pipelines run freely even when the output is blocked.
module fec_rx_queue(
    input wire clk, rst, in_valid,
    output wire in_ready,
    input wire verified,
    output reg out_valid,
    input wire out_ready,
    output reg last,
    output wire fetch, fetch_last
);
    reg [2:0] reserved, available;
    reg [6:0] input_beat, output_beat;
    wire release_slot = out_valid && out_ready && last;
    assign in_ready = !rst && (input_beat != 0 || reserved < 5 || release_slot);
    wire reserve = in_ready && in_valid && input_beat == 0;
    assign fetch = !rst && available != 0 && (!out_valid || out_ready);
    assign fetch_last = output_beat == 67;
    wire finish_read = fetch && fetch_last;

    always @(posedge clk) begin
        if (rst) begin
            reserved <= 0;
            available <= 0;
            input_beat <= 0;
            output_beat <= 0;
            out_valid <= 0;
            last <= 0;
        end else begin
            if (reserve != release_slot)
                reserved <= reserve ? reserved + 1'b1 : reserved - 1'b1;
            if (verified != finish_read)
                available <= verified ? available + 1'b1 : available - 1'b1;
            if (in_ready && in_valid)
                input_beat <= input_beat == 67 ? 0 : input_beat + 1'b1;
            if (fetch)
                output_beat <= fetch_last ? 0 : output_beat + 1'b1;
            if (!out_valid || out_ready) begin
                last <= fetch && fetch_last;
                out_valid <= fetch;
            end
        end
    end

`ifdef FORMAL
    // Allow arbitrary solver latency but no completion without a full word.
    reg initialized = 0;
    reg [2:0] pending;
    wire submitted = in_ready && in_valid && input_beat == 67;
    always @(posedge clk) begin
        initialized <= 1;
        if (rst)
            pending <= 0;
        else if (submitted != verified)
            pending <= submitted ? pending + 1'b1 : pending - 1'b1;
    end
    always @* begin
        if (!initialized)
            assume(rst);
        else if (!rst) begin
            assume(!verified || pending != 0);
            assert(input_beat <= 67 && output_beat <= 67);
            assert(reserved <= 5);
            assert(reserved == {2'b0, pending} + {2'b0, available} +
                               (input_beat != 0) + (out_valid && last));
            assert((out_valid && !last) == (output_beat != 0));
            assert(output_beat == 0 || available != 0);
            assert(out_valid || !last);
            assert(!release_slot || reserved != 0);
            assert(!reserve || reserved < 5 || release_slot);
            assert(!out_valid || out_ready || !fetch);
            assert(input_beat == 0 || in_ready);
        end
    end
`endif
endmodule
