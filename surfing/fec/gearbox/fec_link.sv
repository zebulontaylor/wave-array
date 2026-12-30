// The first 52 chunks are enough to drain a row per tick. Chunk 67
// arrives one tick before the last row leaves. The next codeword can
// then overwrite row 0 while we read row 16.
module fec_egress (
    input wire clk, rst,
    input wire [3:0] bank_valid,
    input wire [1279:0] bank_data,
    input wire [79:0] bank_status,
    output reg out_valid, last,
    output reg [1279:0] result,
    output reg [19:0] status,
    output wire fault
);
    wire [3:0] draining, bad;
    wire [1279:0] selected [0:3];
    wire [19:0] metadata [0:3];
    wire [3:0] final_row;
    genvar b, c, j;
    generate
        for (b = 0; b < 4; b = b + 1) begin : g_bank
            reg [6:0] phase;
            reg active;
            reg [4:0] row;
            reg [19:0] saved;
            wire [19:0] incoming = bank_status[20*b +: 20];

            // Engines may pause between codewords, never within one.
            assign bad[b] = phase != 0 && (!bank_valid[b] || incoming != saved);
            assign draining[b] = active;
            assign final_row[b] = active && row == 16;
            assign metadata[b] = active ? saved : 20'b0;
            always @(posedge clk) begin
                if (rst) begin
                    phase <= 0;
                    active <= 0;
                    row <= 0;
                end else begin
                    if (bank_valid[b]) begin
                        if (phase == 0)
                            saved <= incoming;
                        phase <= phase == 67 ? 0 : phase + 1'b1;
                        if (phase == 51)
                            active <= 1;
                    end
                    if (active) begin
                        row <= row == 16 ? 0 : row + 1'b1;
                        if (row == 16)
                            active <= 0;
                    end
                end
            end

            for (j = 0; j < 4; j = j + 1) begin : g_slice
                reg [319:0] rows [0:16];
                wire [319:0] chunk = active ? rows[row] : 320'b0;
                always @(posedge clk) begin
                    if (!rst && bank_valid[b] && phase[1:0] == j)
                        rows[phase[6:2]] <= bank_data[320*b +: 320];
                end
                for (c = 0; c < 4; c = c + 1) begin : g_word
                    assign selected[b][320*c + 80*j +: 80] = chunk[80*c +: 80];
                end
            end
        end
    endgenerate

    // Two simultaneous drains would corrupt the single output bus.
    assign fault = (|bad) || |(draining & (draining - 4'b1));
    always @(posedge clk) begin
        out_valid <= !rst && (|draining);
        last <= !rst && (|final_row);
        result <= selected[0] | selected[1] | selected[2] | selected[3];
        status <= metadata[0] | metadata[1] | metadata[2] | metadata[3];
    end
endmodule

// One direction of the link. RECEIVE=0 accepts 514 data symbols per
// codeword in a 544-slot frame. RECEIVE=1 returns all 544 symbols.
module fec_codec_bank #(
    parameter integer RECEIVE = 0,
    parameter integer PIPELINED = 0
) (
    input  wire clk, rst, in_valid,
    input  wire [1279:0] data,
    output wire out_valid, last,
    output wire [1279:0] result,
    output wire [15:0] corrected,
    output wire [3:0] failed,
    output reg fault
);
    wire [3:0] launch, done, bad;
    wire [1279:0] chunks, encoded;
    wire [79:0] bank_status;
    wire [19:0] status;
    wire egress_fault;
    fec_ingress ingress(.clk(clk), .rst(rst), .in_valid(in_valid), .data(data),
                        .bank_valid(launch), .bank_data(chunks));
    genvar b, c;
    generate
        for (b = 0; b < 4; b = b + 1) begin : g_bank
            wire [3:0] valid, ready;
            for (c = 0; c < 4; c = c + 1) begin : g_word
                if (RECEIVE) begin : g_rx
                    fec_rx #(.PIPELINED(PIPELINED)) rx(
                        .clk(clk), .rst(rst), .in_valid(launch[b]), .in_ready(ready[c]),
                        .data(chunks[320*b + 80*c +: 80]), .out_ready(1'b1),
                        .out_valid(valid[c]), .result(encoded[320*b + 80*c +: 80]),
                        .corrected(bank_status[20*b + 5*c +: 4]),
                        .failed(bank_status[20*b + 5*c + 4]), .last());
                end else begin : g_tx
                    fec_encode_stream #(.PIPELINED(PIPELINED)) tx(
                        .clk(clk), .rst(rst), .in_valid(launch[b]),
                        .data(chunks[320*b + 80*c +: 80]),
                        .out_valid(valid[c]), .result(encoded[320*b + 80*c +: 80]));
                    assign ready[c] = 1;
                    assign bank_status[20*b + 5*c +: 5] = 0;
                end
            end
            assign done[b] = &valid;
            assign bad[b] = (launch[b] && !(&ready)) || ((|valid) && !done[b]);
        end
        for (c = 0; c < 4; c = c + 1) begin : g_status
            assign corrected[4*c +: 4] = status[5*c +: 4];
            assign failed[c] = status[5*c + 4];
        end
    endgenerate

    fec_egress egress(.clk(clk), .rst(rst), .bank_valid(done), .bank_data(encoded),
                      .bank_status(bank_status), .out_valid(out_valid), .last(last),
                      .result(result), .status(status), .fault(egress_fault));
    // This line interface has no backpressure. Report any broken contract
    // until the next reset, separately from an uncorrectable codeword.
    always @(posedge clk)
        fault <= !rst && (fault || egress_fault || (|bad));
endmodule

module fec_link #(
    parameter integer PIPELINED = 0
) (
    input  wire clk, rst, in_valid,
    input  wire [1279:0] data, error_mask,
    output wire tx_valid, tx_last,
    output wire [1279:0] tx_data,
    output wire out_valid, last,
    output wire [1279:0] result,
    output wire [15:0] corrected,
    output wire [3:0] failed,
    output wire fault
);
    wire tx_fault, rx_fault;
    wire [1279:0] channel = tx_data ^ error_mask;
    fec_codec_bank #(.PIPELINED(PIPELINED)) tx(
        .clk(clk), .rst(rst), .in_valid(in_valid), .data(data),
        .out_valid(tx_valid), .last(tx_last), .result(tx_data),
        .corrected(), .failed(), .fault(tx_fault));
    fec_codec_bank #(.RECEIVE(1), .PIPELINED(PIPELINED)) rx(
        .clk(clk), .rst(rst), .in_valid(tx_valid), .data(channel),
        .out_valid(out_valid), .last(last), .result(result),
        .corrected(corrected), .failed(failed), .fault(rx_fault));
    assign fault = tx_fault || rx_fault;
endmodule
