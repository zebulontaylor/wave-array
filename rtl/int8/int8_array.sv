`timescale 1ns/1ps

`ifdef INT8_FAST
    `define INT8_SUM_WIDTH 24
`else
    `define INT8_SUM_WIDTH 32
`endif

module int8_pe #(
    parameter integer MUL_CYCLES = 2
) (
    input  logic clk, rst,
    input  logic signed [7:0] west, north,
    input  logic [2:0] tags_in,
    output logic signed [7:0] east, south,
    output logic [2:0] tags_out,
    output logic done,
    output logic [`INT8_SUM_WIDTH-1:0] sum
`ifdef INT8_SURF
    , input logic fast0, eval0, fast1, eval1
`endif
);
    // The same registers launch the multiply and forward the operands.
    always_ff @(posedge clk) begin
        east  <= west;
        south <= north;
    end

    logic signed [15:0] product, product_q;
`ifdef INT8_MAPPED
    if (MUL_CYCLES == 2) begin : gen_mapped
        int8_region region (
            .a(east), .b(south), .product(product),
`ifdef INT8_SURF
            .fast0, .eval0, .fast1, .eval1
`else
            .clk
`endif
        );
    end else
`endif
    begin : gen_rtl
        logic signed [15:0] raw_product;
        int8_mul mul (.a(east), .b(south), .product(raw_product));

        if (MUL_CYCLES == 2) begin : gen_midpoint
            always_ff @(posedge clk)
                product <= raw_product;
        end else begin : gen_direct
            assign product = raw_product;
        end
    end

    always_ff @(posedge clk)
        product_q <= product;

    // Tags are {valid, first, last}. Only valid products change the sum.
    logic [2:0] tags_q [0:MUL_CYCLES];
    assign tags_out = tags_q[0];
    wire [2:0] current = tags_q[MUL_CYCLES];
    always_ff @(posedge clk) begin
        if (rst) begin
            for (int i = 0; i <= MUL_CYCLES; i++)
                tags_q[i] <= '0;
        end else begin
            tags_q[0] <= tags_in;
            for (int i = 1; i <= MUL_CYCLES; i++)
                tags_q[i] <= tags_q[i-1];
        end
    end

`ifdef INT8_FAST
    int8_fast accumulator (
        .clk, .rst, .valid(current[2]), .first(current[1]), .last(current[0]),
        .product_q, .sum, .done
    );
`elsif INT8_SLICED
    int8_sliced accumulator (
        .clk, .rst, .valid(current[2]), .first(current[1]), .last(current[0]),
        .product_q, .sum, .done
    );
`else
    wire signed [31:0] term = product_q;
    always_ff @(posedge clk) begin
        if (rst) begin
            done <= 1'b0;
            sum <= '0;
        end else begin
            done <= current[2] && current[0];
            if (current[2])
                sum <= current[1] ? term : sum + term;
        end
    end
`endif
endmodule

module int8_array #(
    parameter integer MUL_CYCLES = 2
) (
    input  logic clk, rst,
    input  logic in_valid, in_first, in_last,
    input  logic [15:0] a, b,
    output logic out_valid,
    output logic [4*`INT8_SUM_WIDTH-1:0] sums
`ifdef INT8_SURF
    , input logic [3:0] fast0, eval0, fast1, eval1
`endif
);
    localparam int WIDTH = `INT8_SUM_WIDTH;
    // A pair launched at n meets at PE (r,c) on edge n+r+c.
    logic signed [7:0] a_skew, b_skew;
    always_ff @(posedge clk) begin
        a_skew <= a[15:8];
        b_skew <= b[15:8];
    end

    wire signed [7:0] east [0:1][0:2];
    wire signed [7:0] south [0:2][0:1];
    assign east[0][0] = a[7:0];
    assign east[1][0] = a_skew;
    assign south[0][0] = b[7:0];
    assign south[0][1] = b_skew;

    // Tags travel east with each row. The second row starts one edge later.
    wire [2:0] tags [0:1][0:2];
    assign tags[0][0] = {in_valid, in_first, in_last};
    assign tags[1][0] = tags[0][1];
    wire done [0:1][0:1];
    assign out_valid = done[1][1];

    for (genvar r = 0; r < 2; r++) begin : gen_row
        for (genvar c = 0; c < 2; c++) begin : gen_col
            localparam int INDEX = 2*r + c;
            localparam int DELAY = 2 - r - c;
            wire [WIDTH-1:0] sum;
            int8_pe #(.MUL_CYCLES(MUL_CYCLES)) pe (
                .clk, .rst,
                .west(east[r][c]), .north(south[r][c]),
                .east(east[r][c+1]), .south(south[r+1][c]),
                .tags_in(tags[r][c]), .tags_out(tags[r][c+1]),
                .done(done[r][c]), .sum
`ifdef INT8_SURF
                , .fast0(fast0[INDEX]), .eval0(eval0[INDEX]),
                .fast1(fast1[INDEX]), .eval1(eval1[INDEX])
`endif
            );

            // Hold earlier sums until PE (1,1) finishes the same matrix.
            if (DELAY == 0) begin : gen_direct
                assign sums[WIDTH*INDEX +: WIDTH] = sum;
            end else begin : gen_align
                logic [WIDTH-1:0] delay_q [0:DELAY-1];
                always_ff @(posedge clk) begin
                    delay_q[0] <= sum;
                    for (int i = 1; i < DELAY; i++)
                        delay_q[i] <= delay_q[i-1];
                end
                assign sums[WIDTH*INDEX +: WIDTH] = delay_q[DELAY-1];
            end
        end
    end
endmodule

`undef INT8_SUM_WIDTH
