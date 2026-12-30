`timescale 1ns/1ps

// Each row holds a clock code followed by the first capture indices for
// taps 0, 1, 2 and 3, in that order. Both polarities use the same indices.
module pvt_decode #(
    parameter PRESETS = {
        20'h1_1111, 20'h2_1112, 20'h3_1122, 20'h4_1222,
        20'h5_2222, 20'h6_2233, 20'h7_3344, 20'h8_3345,
        20'h9_3445
    }
) (
    input  logic       ref_clk, clear, observe,
    input  logic [3:0] age, reached,
    output logic [3:0] code
);
    localparam integer ROWS = $bits(PRESETS) / 20;
    logic [ROWS-1:0] possible;

    for (genvar i = 0; i < ROWS; i++) begin : candidate
        localparam [15:0] COUNTS = PRESETS[20*i +: 16];
        wire [3:0] expected;
        for (genvar j = 0; j < 4; j++) begin : tap
            // At age 3 we inspect capture 1. Require the old level before
            // the predicted index and the new level at every later sample.
            assign expected[j] = age >= COUNTS[15-4*j -: 4] + 2;
        end
        always_ff @(posedge ref_clk) begin
            if (clear) possible[i] <= 1;
            else if (observe) begin
                // A failed or unknown comparison eliminates the row until
                // the controller starts a fresh measurement.
                if (reached == expected) possible[i] <= possible[i];
                else possible[i] <= 0;
            end
        end
    end

    // An empty or ambiguous set has no selectable clock.
    always_comb begin
        code = 0;
        for (integer i = 0; i < ROWS; i++)
            if (possible == (1 << i)) code = PRESETS[20*i+16 +: 4];
    end
endmodule
