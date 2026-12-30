`timescale 1ns/1ps

module elastic_tile #(
    parameter bit PIPELINED = 1'b1
) (
    input  logic        clk,
    input  logic        rst,
    input  logic        in_valid,
    output logic        in_ready,
    input  logic [31:0] rows,
    input  logic [31:0] cols,
    output logic        out_valid,
    input  logic        out_ready,
    output logic [39:0] sums
);
    // Match the RTL capture edge. Neither the tile nor its clock can stall.
    localparam int K = PIPELINED ? 2 : 1;
    logic launch, unused_tile_valid;
    logic [39:0] result;

    dot4_tile #(.PIPELINED(PIPELINED)) tile (
        .clk, .rst, .in_valid(launch), .rows, .cols,
        .out_valid(unused_tile_valid), .sums(result)
    );

    wave_boundary #(.WIDTH(40), .K(K)) boundary (
        .clk, .rst, .in_valid, .in_ready, .launch, .result,
        .out_valid, .out_ready, .out_data(sums)
    );
endmodule
