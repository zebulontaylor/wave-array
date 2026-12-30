// The input is four codewords in parallel, each with 32 symbols per beat.
// Every 17 accepted beats start one bank. Each bank drains in 68 ticks.
module fec_ingress (
    input  wire clk, rst, in_valid,
    input  wire [1279:0] data,
    output wire [3:0] bank_valid,
    output wire [1279:0] bank_data
);
    reg [1:0] bank;
    reg [4:0] row;
    always @(posedge clk) begin
        if (rst) begin
            bank <= 0;
            row <= 0;
        end else if (in_valid) begin
            if (row == 16) begin
                bank <= bank + 1'b1;
                row <= 0;
            end else begin
                row <= row + 1'b1;
            end
        end
    end

    genvar b, c;
    generate
        for (b = 0; b < 4; b = b + 1) begin : g_bank
            // For row i the last read is at 1+4*i ticks after the group
            // completes. The next write is at least 52+i ticks later.
            reg [1279:0] rows [0:16];
            reg [1279:0] unpack;
            reg active, valid;
            reg [6:0] phase;
            wire write_row = in_valid && bank == b;

            always @(posedge clk) begin
                if (write_row && !rst)
                    rows[row] <= data;
                if (active && phase[1:0] == 0)
                    unpack <= rows[phase[6:2]];
                else
                    unpack <= unpack >> 80;
            end

            always @(posedge clk) begin
                if (rst) begin
                    phase <= 0;
                    active <= 0;
                    valid <= 0;
                end else begin
                    valid <= active;
                    if (active)
                        phase <= phase == 67 ? 0 : phase + 1'b1;
                    // On a full stream these two events coincide.
                    if (write_row && row == 16)
                        active <= 1;
                    else if (phase == 67)
                        active <= 0;
                end
            end

            assign bank_valid[b] = valid;
            for (c = 0; c < 4; c = c + 1) begin : g_word
                assign bank_data[320*b + 80*c +: 80] = unpack[320*c +: 80];
            end
        end
    endgenerate
endmodule

// When group g ends at k, all four engines in bank g%4 sample symbols
// 0..7 at k+2. Fixed latency and group spacing give at most one return
// per tick. Register the selected bank before exposing its 120 roots.
module fec_bank #(
    parameter integer PIPELINED = 0,
    parameter integer WAVE_LATENCY = 1
) (
    input  wire clk, rst, in_valid,
    input  wire [1279:0] data,
    output reg out_valid,
    output reg [1199:0] result
);
    wire [3:0] bank_valid;
    wire [1279:0] bank_data;
    fec_ingress ingress(.clk(clk), .rst(rst), .in_valid(in_valid), .data(data),
                        .bank_valid(bank_valid), .bank_data(bank_data));

    wire [3:0] done;
    wire [1199:0] selected [0:3];
    genvar b, c;
    generate
        for (b = 0; b < 4; b = b + 1) begin : g_bank
            wire [3:0] word_valid;
            wire [1199:0] roots;
            for (c = 0; c < 4; c = c + 1) begin : g_word
                fec_stream #(.PIPELINED(PIPELINED), .WAVE_LATENCY(WAVE_LATENCY)) engine(
                    .clk(clk), .rst(rst), .in_valid(bank_valid[b]),
                    .data(bank_data[320*b + 80*c +: 80]),
                    .out_valid(word_valid[c]), .result(roots[300*c +: 300]));
            end
            assign done[b] = &word_valid;
            assign selected[b] = {1200{done[b]}} & roots;
        end
    endgenerate

    always @(posedge clk) begin
        out_valid <= !rst && (|done);
        result <= selected[0] | selected[1] | selected[2] | selected[3];
    end
endmodule
