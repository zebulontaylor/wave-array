`timescale 1ns/1ps

module wave_boundary #(
    parameter int unsigned WIDTH = 40,
    parameter int unsigned K = 2
) (
    input  logic             clk,
    input  logic             rst,
    input  logic             in_valid,
    output logic             in_ready,
    output logic             launch,
    input  logic [WIDTH-1:0] result,
    output logic             out_valid,
    input  logic             out_ready,
    output logic [WIDTH-1:0] out_data
);
    if (K == 0 || WIDTH == 0) begin : gen_invalid_config
        initial $fatal(1, "K and WIDTH must both be positive");
    end

    // A launch at n can retire at n+K+2. Its credit is reusable at n+K+3.
    localparam int DEPTH = K + 3;
    localparam int PTR_W = $clog2(DEPTH);
    localparam int COUNT_W = $clog2(DEPTH + 1);

    logic [COUNT_W-1:0] reserved, queued;
    logic [PTR_W-1:0] head, tail;
    logic [WIDTH-1:0] fifo [0:DEPTH-1];
    logic [K:0] pending;
    logic push, pop;

    assign in_ready = !rst && reserved < COUNT_W'(DEPTH);
    assign launch = in_valid && in_ready;
    assign out_valid = !rst && queued != 0;
    assign out_data = fifo[head];
    assign pop = out_valid && out_ready;

    // The kernel updates its result register at n+K, so sample it one edge later.
    assign push = pending[K];

    function automatic logic [PTR_W-1:0] advance(input logic [PTR_W-1:0] ptr);
        advance = ptr == PTR_W'(DEPTH - 1) ? '0 : ptr + 1'b1;
    endfunction

    always_ff @(posedge clk) begin
        if (rst) begin
            reserved <= '0;
            queued <= '0;
            pending <= '0;
            head <= '0;
            tail <= '0;
        end else begin
            pending <= {pending[K-1:0], launch};

            // Each reservation covers either a pending wave or a queued word.
            reserved <= reserved + COUNT_W'(launch) - COUNT_W'(pop);
            queued <= queued + COUNT_W'(push) - COUNT_W'(pop);
            if (push) begin
                fifo[tail] <= result;
                tail <= advance(tail);
            end
            if (pop)
                head <= advance(head);
        end
    end

`ifdef FORMAL
    logic [DEPTH-1:0] draining;
    always_ff @(posedge clk) begin
        if (rst)
            draining <= '0;
        else
            draining <= {draining[DEPTH-2:0], out_ready && !launch};
    end

    // A return spends an existing reservation, even when the consumer stalls.
    always_comb begin
        if (!rst) begin
            assert (reserved <= DEPTH);
            assert (reserved == queued + $countones(pending));
            assert (head < DEPTH && tail < DEPTH);
            assert (!push || queued < DEPTH);
            assert (!pop || queued != 0);
            assert (!(&draining) || reserved == 0);
        end
    end
`endif
endmodule
