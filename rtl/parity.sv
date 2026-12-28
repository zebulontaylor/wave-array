`timescale 1ns/1ps

module parity_partials (
    input  logic [63:0] data,
    output logic [7:0]  partial
);
    for (genvar lane = 0; lane < 8; lane++) begin : gen_lane
        assign partial[lane] = ^data[8*lane +: 8];
    end
endmodule

module parity_pipe (
    input  logic        clk,
    input  logic [63:0] data,
    output logic        result
);
    logic [63:0] data_q;
    logic [7:0] partial, partial_q;

    parity_partials reduce (.data(data_q), .partial(partial));

    always_ff @(posedge clk) begin
        data_q <= data;
        partial_q <= partial;
        result <= ^partial_q;
    end
endmodule

module parity_wave (
    input  logic        clk,
    input  logic [63:0] data,
    output logic        result
);
    logic [63:0] data_q;
    logic [7:0] partial;

    parity_partials reduce (.data(data_q), .partial(partial));

    always_ff @(posedge clk) begin
        data_q <= data;
        result <= ^partial;
    end
endmodule
