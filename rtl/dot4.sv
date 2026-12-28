`timescale 1ns/1ps

module dot4_products (
    input  logic [15:0] a,
    input  logic [15:0] b,
    output logic [31:0] products
);
    for (genvar lane = 0; lane < 4; lane++) begin : gen_product
        assign products[8*lane +: 8] = a[4*lane +: 4] * b[4*lane +: 4];
    end
endmodule

module dot4_reduce (
    input  logic [31:0] products,
    output logic [9:0]  sum
);
    logic [8:0] low_pair, high_pair;

    assign low_pair  = {1'b0, products[7:0]}  + {1'b0, products[15:8]};
    assign high_pair = {1'b0, products[23:16]} + {1'b0, products[31:24]};
    assign sum = {1'b0, low_pair} + {1'b0, high_pair};
endmodule

module dot4_pipe (
    input  logic        clk,
    input  logic [15:0] a,
    input  logic [15:0] b,
    output logic [9:0]  sum
);
    logic [15:0] a_q, b_q;
    logic [31:0] products, products_q;
    logic [9:0]  next_sum;

    dot4_products multiply (.a(a_q), .b(b_q), .products(products));
    dot4_reduce reduce (.products(products_q), .sum(next_sum));

    always_ff @(posedge clk) begin
        a_q <= a;
        b_q <= b;
        products_q <= products;
        sum <= next_sum;
    end
endmodule

module dot4_wave (
    input  logic        clk,
    input  logic [15:0] a,
    input  logic [15:0] b,
    output logic [9:0]  sum
);
    logic [15:0] a_q, b_q;
    logic [31:0] products;
    logic [9:0]  next_sum;

    dot4_products multiply (.a(a_q), .b(b_q), .products(products));
    dot4_reduce reduce (.products(products), .sum(next_sum));

    always_ff @(posedge clk) begin
        a_q <= a;
        b_q <= b;
        sum <= next_sum;
    end
endmodule
