`timescale 1ns/1ps

module boundary_check #(
    parameter int unsigned K = 2
) (
    input clk, rst, in_valid, out_ready,
    input [1:0] token,
    output correct
);
    localparam int DEPTH = K + 3;
    localparam int COUNT_W = $clog2(DEPTH + 1);
    localparam int AGE_W = $clog2(K + 2);

    // An always-running kernel returns arbitrary tokens, even on invalid cycles.
    logic [1:0] pipe [0:K];
    always_ff @(posedge clk) begin
        pipe[0] <= token;
        for (int i = 1; i <= K; i++)
            pipe[i] <= pipe[i-1];
    end

    wire in_ready, out_valid, launch;
    wire [1:0] out_data;
    wave_boundary #(.K(K), .WIDTH(2)) dut (
        .clk, .rst, .in_valid, .in_ready, .launch, .result(pipe[K]),
        .out_valid, .out_ready, .out_data
    );

    // The reference queue stores inputs immediately. Each entry counts down
    // to its first legal transfer edge, independently of downstream stalls.
    logic [1:0] expected [0:DEPTH-1];
    logic [AGE_W-1:0] delay_left [0:DEPTH-1];
    logic [COUNT_W-1:0] count;
    wire ready = !rst && count < COUNT_W'(DEPTH);
    wire valid = !rst && count != 0 && delay_left[0] == 0;
    wire accept = ready && in_valid;
    wire retire = valid && out_ready;
    wire [31:0] offset = retire ? 1 : 0;
    wire [COUNT_W-1:0] kept = count - COUNT_W'(retire);

    always_ff @(posedge clk) begin
        if (rst) begin
            count <= '0;
        end else begin
            count <= kept + COUNT_W'(accept);
            for (int i = 0; i < DEPTH; i++) begin
                if (accept && kept == COUNT_W'(i)) begin
                    expected[i] <= token;
                    delay_left[i] <= AGE_W'(K + 1);
                end else if (i < kept) begin
                    expected[i] <= expected[i + offset];
                    if (delay_left[i + offset] != 0)
                        delay_left[i] <= delay_left[i + offset] - 1'b1;
                    else
                        delay_left[i] <= 0;
                end
            end
        end
    end

    assign correct = (in_ready == ready) && (out_valid == valid) &&
                     (launch == accept) && (!valid || out_data == expected[0]);
endmodule
