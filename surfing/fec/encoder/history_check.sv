// One arbitrary map bit. Every bit of the history follows the same tag.
module history_check #(
    parameter integer LATENCY = 2
)(
    input wire clk, rst, in_valid, bit_in
);
    reg [LATENCY:0] flight;
    reg [2:0] last_three;
    reg started = 0;
    wire delayed;
    fec_tx_history #(.LATENCY(LATENCY), .WIDTH(1)) dut(
        .clk, .rst, .in_valid, .mapped(flight[LATENCY]), .delayed);

    always @(posedge clk) begin
        flight <= {flight[LATENCY-1:0], bit_in};
        if (rst) begin
            last_three <= 0;
            started <= 1;
        end else if (in_valid)
            last_three <= {last_three[1:0], bit_in};
        if (started)
            assert(delayed == last_three[2]);
    end
endmodule
