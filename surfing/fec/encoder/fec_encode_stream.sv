// Every third accepted beat reuses a slot. A two-cycle map can return
// exactly as its slot is consumed. Shorter delays and gaps need storage.
module fec_tx_history #(
    parameter integer LATENCY = 2,
    parameter integer WIDTH = 140
)(
    input wire clk, rst, in_valid,
    input wire [WIDTH-1:0] mapped,
    output wire [WIDTH-1:0] delayed
);
    reg [1:0] cursor;
    reg [1:0] tags [0:LATENCY];
    reg [LATENCY:0] pending;
    reg [WIDTH-1:0] slots [0:2];

    wire returned = pending[LATENCY];
    wire [1:0] index = tags[LATENCY];
    assign delayed = returned && index == cursor ? mapped : slots[cursor];

    integer i;
    always @(posedge clk) begin
        if (rst) begin
            cursor <= 0;
            pending <= 0;
            for (i = 0; i < 3; i = i+1)
                slots[i] <= 0;
        end else begin
            pending <= {pending[LATENCY-1:0], in_valid};
            tags[0] <= cursor;
            for (i = 1; i <= LATENCY; i = i+1)
                tags[i] <= tags[i-1];
            if (in_valid)
                cursor <= cursor == 2 ? 0 : cursor + 1'b1;
            if (returned)
                slots[index] <= mapped;
        end
    end
endmodule

// The head of the current remainder is the XOR of four taps of
// increasingly old map results. Only the first tap is needed next beat.
module fec_tx_core #(
    parameter integer LATENCY = 2
)(
    input wire clk, rst, in_valid,
    input wire [79:0] data,
    output wire [79:0] feedback,
    input wire [139:0] mapped,
    output reg out_valid,
    output reg [79:0] result
);
    reg [6:0] beat;
    reg [79:0] feedback_q, tap1_q;
    reg [59:0] tap3_q;
    wire [159:0] early;
    wire [139:0] late;
    fec_tx_head direct(.data(feedback_q), .result(early));
    fec_tx_history #(.LATENCY(LATENCY)) history(
        .clk, .rst, .in_valid, .mapped, .delayed(late));

    wire [79:0] head = (early[79:0] ^ tap1_q) ^ (late[79:0] ^ {20'b0, tap3_q});
    // Six leading zero symbols align m0 with the end of beat 64.
    // Three zero feedbacks then shift out the remaining parity groups.
    reg [79:0] data_q;
    wire [79:0] dividend = {data[19:0], data_q[79:20]};
    assign feedback = !in_valid || rst || beat > 64 ? 80'b0 :
                      beat == 0 ? {data[19:0], 60'b0} :
                                  dividend ^ head;

    reg present, mix;
    always @(posedge clk) begin
        if (rst) begin
            beat <= 0;
            feedback_q <= 0;
            tap1_q <= 0;
            tap3_q <= 0;
            present <= 0;
            out_valid <= 0;
        end else begin
            present <= in_valid;
            out_valid <= present;
            // Beat 64 keeps its two data symbols. Beats 65..67 start
            // with the two still unused parity symbols of the prior head.
            result <= mix ? {head[59:0], data_q[19:0]} : data_q;
            if (in_valid) begin
                beat <= beat == 67 ? 0 : beat + 1'b1;
                feedback_q <= feedback;
                tap1_q <= early[159:80];
                tap3_q <= late[139:80];
                mix <= beat >= 64;
                data_q <= beat > 64 ? {60'b0, head[79:60]} : data;
            end
        end
    end
endmodule

module fec_encode_stream #(
    parameter integer PIPELINED = 0,
    parameter integer WAVE_LATENCY = 1
)(
    input wire clk, rst, in_valid,
    input wire [79:0] data,
    output wire out_valid,
    output wire [79:0] result
);
    wire [79:0] feedback;
    wire [139:0] mapped;
    localparam integer LATENCY = PIPELINED ? 2 : WAVE_LATENCY;
    fec_tx_core #(.LATENCY(LATENCY)) core(
        .clk, .rst, .in_valid, .data, .feedback, .mapped, .out_valid, .result);
    generate
        if (PIPELINED) begin : gen_pipe
            fec_tx_tail_pipe tail(.clk, .data(feedback), .result(mapped));
        end else begin : gen_wave
            if (WAVE_LATENCY < 1 || WAVE_LATENCY > 2)
                initial $fatal(1, "tail capture must be one or two edges after launch");
            fec_tx_tail_wave tail(.clk, .data(feedback), .result(mapped));
        end
    endgenerate
endmodule

module fec_encode_elastic #(
    parameter integer PIPELINED = 0,
    parameter integer WAVE_LATENCY = 1
)(
    input wire clk, rst, in_valid,
    output wire in_ready,
    input wire [79:0] data,
    output wire out_valid,
    input wire out_ready,
    output wire [79:0] result
);
    wire launch, captured;
    wire [79:0] encoded;
    fec_encode_stream #(.PIPELINED(PIPELINED), .WAVE_LATENCY(WAVE_LATENCY)) stream(
        .clk, .rst, .in_valid(launch), .data, .out_valid(captured), .result(encoded));
    wave_boundary #(.WIDTH(80), .K(1)) boundary(
        .clk, .rst, .in_valid, .in_ready, .launch, .result(encoded),
        .out_valid, .out_ready, .out_data(result));
endmodule
