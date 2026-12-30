// Compare the skewed mesh with one synchronous weight bank and four
// independent dot products. A load takes effect on the launch edge.
module ws4_mesh_check #(
    parameter integer GROUP = 1
) (
    input wire clk,
    input wire w_load,
    input wire [15:0] w_in, a
);
    localparam integer DELAY = 2 * (4 / GROUP) - 2;
    wire [39:0] dots;
    ws4_mesh #(.GROUP(GROUP)) dut (.*);

    logic [63:0] w;
    logic [15:0] a_q;
    logic [39:0] expected [0:DELAY];
    always_ff @(posedge clk) begin
        a_q <= a;
        if (w_load)
            w <= {w[47:0], w_in};
        for (int t = 1; t <= DELAY; t++)
            expected[t] <= expected[t-1];
    end
    for (genvar c = 0; c < 4; c++) begin : gen_ref
        assign expected[0][10*c +: 10] =
            a_q[3:0]   * w[     4*c +: 4] +
            a_q[7:4]   * w[16 + 4*c +: 4] +
            a_q[11:8]  * w[32 + 4*c +: 4] +
            a_q[15:12] * w[48 + 4*c +: 4];
    end
    // Start checking on the fourth load, including any gaps in the fill.
    logic [3:0] loaded = 0;
    logic [DELAY:0] check_q = 0;
    always_ff @(posedge clk) begin
        if (w_load)
            loaded <= {loaded[2:0], 1'b1};
        check_q[0] <= loaded[3] || (loaded[2] && w_load);
        for (int t = 1; t <= DELAY; t++)
            check_q[t] <= check_q[t-1];
    end
    always_comb begin
        cover (check_q[DELAY]);
        if (check_q[DELAY]) assert (dots == expected[DELAY]);
    end
endmodule
