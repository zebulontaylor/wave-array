`timescale 1ns/1ps

// The external source accepts clk_code only while clk_req is high.
// Use wave_clock_bridge on the raw tile clock for launch control and drain.
module wave_clock_pvt (
    input  logic       ref_clk, rst, recalibrate,
    input  logic [3:0] taps,
    input  logic       clk_locked, drained,
    output logic       probe,
    output logic [3:0] clk_code,
    output logic       clk_req, run, fault
);
    typedef enum logic [2:0] {CLEAR, MEASURE, DECODE, REQUEST, LOCK, ACTIVE, DRAIN, FAILED} state_t;
    state_t state;
    logic [3:0] age, sample, decoded;
    logic second_pair, stop_pending;
    (* async_reg = "true" *) logic [1:0] lock_sync, idle_sync;

    always_ff @(posedge ref_clk) begin
        sample <= taps;
        if (rst) begin
            lock_sync <= '1;
            idle_sync <= '0;
        end else begin
            lock_sync <= {lock_sync[0], clk_locked};
            idle_sync <= {idle_sync[0], drained};
        end
    end

    wire parked = idle_sync[1] && !lock_sync[1];
    assign fault = state == FAILED;

    pvt_decode decoder (
        .ref_clk(ref_clk), .clear(state == CLEAR),
        .observe(state == MEASURE && age >= 3), .age(age),
        .reached(probe ? sample : ~sample), .code(decoded)
    );

    always_ff @(posedge ref_clk) begin
        if (rst) begin
            state <= CLEAR;
            age <= 0;
            probe <= 0;
            clk_code <= 0;
            clk_req <= 0;
            run <= 0;
            second_pair <= 0;
            stop_pending <= 0;
        end else begin
            case (state)
                CLEAR: begin
                    // Wait out any stale lock and flush the unreset chain.
                    if (parked) begin
                        if (age == 12) begin
                            age <= 0;
                            second_pair <= 0;
                            if (sample == 0) begin
                                probe <= 1;
                                state <= MEASURE;
                            end else state <= FAILED;
                        end else age <= age + 1'b1;
                    end else age <= 0;
                end
                MEASURE: begin
                    // For a change at n the sensor launches at n+1. Capture
                    // k reaches sample at n+2+k and the decoder at n+3+k.
                    if (parked) begin
                        if (age == 12) begin
                            age <= 0;
                            if (probe) probe <= 0;
                            else if (second_pair) state <= DECODE;
                            else begin
                                second_pair <= 1;
                                probe <= 1;
                            end
                        end else age <= age + 1'b1;
                    end else begin
                        probe <= 0;
                        state <= FAILED;
                    end
                end
                DECODE: begin
                    clk_code <= decoded;
                    if (parked && decoded != 0) state <= REQUEST;
                    else state <= FAILED;
                end
                REQUEST: begin
                    if (parked) begin
                        clk_req <= 1;
                        state <= LOCK;
                    end else state <= FAILED;
                end
                LOCK: begin
                    if (lock_sync[1] && idle_sync[1]) begin
                        if (age[0]) begin
                            run <= 1;
                            state <= ACTIVE;
                        end else age <= 1;
                    end else age <= 0;
                end
                ACTIVE: begin
                    if (lock_sync[1]) begin
                        // A stop can precede the bridge's first launch.
                        // Wait for its busy acknowledgment before draining.
                        if (recalibrate || stop_pending) begin
                            if (!idle_sync[1]) begin
                                run <= 0;
                                stop_pending <= 0;
                                state <= DRAIN;
                            end else stop_pending <= 1;
                        end
                    end else begin
                        run <= 0;
                        state <= FAILED;
                    end
                end
                DRAIN: begin
                    if (lock_sync[1]) begin
                        if (idle_sync[1]) begin
                            clk_req <= 0;
                            age <= 0;
                            state <= CLEAR;
                        end
                    end else state <= FAILED;
                end
                // Preserve an outstanding request on lock loss until reset.
                default: state <= FAILED;
            endcase
        end
    end
endmodule
