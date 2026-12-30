// Rank hits by lane. The absolute count saturates at 15 for the whole
// word, even though the destination slots start at zero in each window.
module fec_sparse_rank(
    input wire [7:0] hit,
    input wire [3:0] used, base,
    output wire [119:0] select,
    output wire [3:0] count, next_used, fill,
    output wire overflow
);
    wire [3:0] prefix [0:8];
    assign prefix[0] = 0;
    genvar lane, slot;
    generate
        for (lane = 0; lane < 8; lane = lane+1) begin : gen_rank
            assign prefix[lane+1] = prefix[lane] + hit[lane];
            wire [4:0] rank = {1'b0, used} + prefix[lane];
            wire [4:0] index = rank - base;
            for (slot = 0; slot < 15; slot = slot+1) begin : gen_select
                assign select[8*slot+lane] = hit[lane] && rank < 15 && index == slot;
            end
        end
    endgenerate
    assign count = prefix[8];
    wire [4:0] total = {1'b0, used} + count;
    assign overflow = total > 15;
    assign next_used = overflow ? 4'd15 : total[3:0];
    assign fill = next_used - base;
endmodule

// A window holds 17 consecutive eight-position evaluations. The divider
// drains at most 15 tuples while the next window fills.
module fec_sparse_forney #(
    parameter integer EXTRA = 0
)(
    input wire clk, rst, in_valid,
    input wire [239:0] values,
    output reg out_valid,
    output reg [79:0] delta,
    output reg [3:0] root_count,
    output reg failed
);
    localparam integer DIV = 15 + EXTRA;
    localparam integer DELAY = 51 + EXTRA;
    reg [4:0] row, output_row;
    reg [1:0] window;
    reg [3:0] used, base;
    wire [7:0] hit, invalid;
    wire [119:0] select;
    wire [3:0] count, next_used, fill;
    wire overflow;
    wire last = in_valid && row == 16;
    reg [33+EXTRA:0] done;
    reg [DELAY-1:0] valid;
    reg [4:0] status [0:DELAY-1];

    reg [119:0] picks;
    reg [27:0] tuple [0:7];
    reg [27:0] collected [0:14];
    reg [3:0] size_q, size_qq;
    genvar i, j;
    generate
        for (i = 0; i < 8; i = i+1) begin : gen_hit
            wire [9:0] even = values[30*i +: 10];
            wire [9:0] odd = values[30*i+10 +: 10];
            wire [9:0] omega = values[30*i+20 +: 10];
            assign hit[i] = even == odd;
            assign invalid[i] = hit[i] && (odd == 0 || omega == 0);
            always @(posedge clk) tuple[i] <= {row, i[2:0], odd, omega};
        end
        for (i = 0; i < 15; i = i+1) begin : gen_collect
            wire [27:0] terms [0:7];
            for (j = 0; j < 8; j = j+1) begin : gen_terms
                assign terms[j] = {28{picks[8*i+j]}} & tuple[j];
            end
            always @(posedge clk)
                if (|picks[8*i +: 8])
                    collected[i] <= ((terms[0] | terms[1]) | (terms[2] | terms[3])) |
                                    ((terms[4] | terms[5]) | (terms[6] | terms[7]));
        end
    endgenerate
    fec_sparse_rank ranker(.hit, .used, .base, .select, .count, .next_used, .fill, .overflow);

    integer k;
    always @(posedge clk) begin
        size_q <= fill;
        size_qq <= size_q;
        status[0] <= {overflow || (|invalid), count};
        for (k = 1; k < DELAY; k = k+1)
            status[k] <= status[k-1];
        if (rst) begin
            row <= 0;
            window <= 0;
            base <= 0;
            used <= 0;
            valid <= 0;
            done <= 0;
            picks <= 0;
        end else begin
            done <= {done[32+EXTRA:0], last};
            valid <= {valid[DELAY-2:0], in_valid};
            picks <= in_valid ? select : 0;
            if (in_valid) begin
                used <= last && window == 3 ? 0 : next_used;
                row <= last ? 0 : row + 1'b1;
                if (last) begin
                    window <= window + 1'b1;
                    base <= window == 3 ? 0 : next_used;
                end
            end
        end
    end

    // Hold both operands on idle clocks. The divider clock runs through
    // bubbles so all previously issued roots reach the expected edge.
    reg [27:0] queue [0:14];
    reg [3:0] left;
    reg [9:0] denominator, numerator;
    reg [8:0] tag [0:DIV];
    wire [9:0] magnitude;
    wire unused_hit, unused_bad;
    fec_eval_lane divider(
        .clk, .even(denominator), .odd(denominator), .omega(numerator),
        .hit(unused_hit), .bad(unused_bad), .magnitude);
    integer q;
    always @(posedge clk) begin
        if (rst) begin
            left <= 0;
            denominator <= 0;
            numerator <= 0;
            tag[0] <= 0;
        end else begin
            tag[0] <= {left != 0, queue[0][27:20]};
            if (done[1]) begin
                for (q = 0; q < 15; q = q+1)
                    queue[q] <= collected[q];
                left <= size_qq;
            end else if (left != 0) begin
                {denominator, numerator} <= queue[0][19:0];
                for (q = 0; q < 14; q = q+1)
                    queue[q] <= queue[q+1];
                left <= left - 1'b1;
            end
        end
        for (q = 1; q <= DIV; q = q+1)
            tag[q] <= tag[q-1];
    end

    // At the snapshot edge the last 15 pipeline outputs are exactly the
    // service slots of one window. Invalid tags mask unused slots.
    reg [18:0] solved [0:14], active [0:14];
    integer r;
    always @(posedge clk) begin
        solved[0] <= {tag[DIV], magnitude};
        for (r = 1; r < 15; r = r+1)
            solved[r] <= solved[r-1];
        if (done[33+EXTRA])
            for (r = 0; r < 15; r = r+1)
                active[r] <= solved[r];
        if (rst) begin
            output_row <= 0;
            out_valid <= 0;
            failed <= 0;
        end else begin
            out_valid <= valid[DELAY-1];
            root_count <= status[DELAY-1][3:0];
            failed <= valid[DELAY-1] && status[DELAY-1][4];
            if (valid[DELAY-1])
                output_row <= output_row == 16 ? 0 : output_row + 1'b1;
        end
    end
    generate
        for (i = 0; i < 8; i = i+1) begin : gen_scatter
            wire [9:0] terms [0:14];
            for (j = 0; j < 15; j = j+1) begin : gen_terms
                wire match = active[j][18] && active[j][17:10] == {output_row, i[2:0]};
                assign terms[j] = {10{match}} & active[j][9:0];
            end
            always @(posedge clk)
                delta[10*i +: 10] <= ((terms[0] | terms[1]) | (terms[2] | terms[3])) |
                                    ((terms[4] | terms[5]) | (terms[6] | terms[7])) |
                                    ((terms[8] | terms[9]) | (terms[10] | terms[11])) |
                                    ((terms[12] | terms[13]) | terms[14]);
        end
    endgenerate
endmodule

module fec_sparse #(
    parameter integer PIPELINED = 0,
    parameter integer WAVE_LATENCY = 1,
    parameter integer EXTRA = 0
)(
    input wire clk, rst, in_valid,
    input wire [159:0] locator,
    input wire [149:0] evaluator,
    output wire out_valid,
    output wire [79:0] delta,
    output wire [3:0] root_count,
    output wire failed
);
    wire [239:0] values;
    wire positions_valid;
    fec_sparse_scan #(.PIPELINED(PIPELINED), .WAVE_LATENCY(WAVE_LATENCY)) scanner(
        .clk, .rst, .in_valid, .locator, .evaluator, .values, .positions_valid);
    fec_sparse_forney #(.EXTRA(EXTRA)) correct(
        .clk, .rst, .in_valid(positions_valid), .values, .out_valid, .delta, .root_count, .failed);
endmodule
