`timescale 1ns/1ps

// ref_clk drives both this controller and the launch and capture flops of
// delay_sensor_wave. Only the external clock source changes the tile clock.
module wave_clock (
    input  logic       ref_clk, rst, recalibrate,
    input  logic [1:0] taps,
    input  logic       clk_locked, drained,
    output logic       probe,
    output logic [1:0] clk_code,
    output logic       clk_req, run, fault
);
    typedef enum logic [2:0] {CLEAR, RISE, FALL, LOCK, ACTIVE, DRAIN, FAILED} state_t;
    state_t state;
    logic [2:0] age;
    logic stop_pending;
    logic [1:0] sample;
    (* async_reg = "true" *) logic [1:0] lock_sync, idle_sync;

    // A tap is set if the edge reached its sensor flop by the next clock.
    // Keep zero as a reject code, including for unknown samples in simulation.
    function automatic logic [1:0] classify(input logic [1:0] reached);
        case (reached)
            2'b11:   classify = 1;
            2'b01:   classify = 2;
            2'b00:   classify = 3;
            default: classify = 0;
        endcase
    endfunction

    always_ff @(posedge ref_clk) begin
        sample <= taps;
        lock_sync <= {lock_sync[0], clk_locked};
        idle_sync <= {idle_sync[0], drained};
        if (rst) begin
            lock_sync <= '1;
            idle_sync <= '0;
        end
    end

    assign fault = state == FAILED;

    always_ff @(posedge ref_clk) begin
        if (rst) begin
            state <= CLEAR;
            age <= 0;
            probe <= 0;
            clk_code <= 0;
            clk_req <= 0;
            run <= 0;
            stop_pending <= 0;
        end else begin
            case (state)
                CLEAR: begin
                    // Wait for the previous request to be acknowledged off.
                    // A full low interval also flushes the unreset sensor.
                    if (idle_sync[1] && !lock_sync[1]) begin
                        if (age == 7) begin
                            age <= 0;
                            if (sample == 2'b00) begin
                                probe <= 1;
                                state <= RISE;
                            end else state <= FAILED;
                        end else age <= age + 1'b1;
                    end else age <= 0;
                end
                RISE, FALL: begin
                    age <= age + 1'b1;
                    // From the probe change at n, launch at n+1, capture
                    // at n+2 and register taps at n+3. Read them at n+4.
                    if (age == 3) begin
                        if (state == RISE) begin
                            clk_code <= classify(sample);
                            if (classify(sample) == 0) state <= FAILED;
                        end else if (classify(~sample) != clk_code)
                            state <= FAILED;
                    end
                    // At n+8 the sample includes five sensor periods of flight.
                    if (age == 7) begin
                        age <= 0;
                        probe <= 0;
                        if (sample == {2{probe}} && idle_sync[1] && !lock_sync[1]) begin
                            if (state == RISE) state <= FALL;
                            else begin
                                clk_req <= 1;
                                state <= LOCK;
                            end
                        end else state <= FAILED;
                    end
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
                        // Even a stop received immediately after run must
                        // wait for the bridge to acknowledge startup.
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
                // Lock loss invalidates the stream. Freeze any outstanding
                // clock request and require a system reset to discard it.
                default: state <= FAILED;
            endcase
        end
    end
endmodule

// The raw source clock must run during reset, startup and drain. A valid
// launch on edge n has a registered result at n+2, readable on edge n+3.
module wave_clock_bridge (
    input  logic tile_clk, rst, run,
    output logic launch_enable, drained
);
    (* async_reg = "true" *) logic [1:0] run_sync;
    logic [1:0] pending;
    assign launch_enable = run_sync[1];

    always_ff @(posedge tile_clk) begin
        if (rst) begin
            run_sync <= '0;
            pending <= '0;
            drained <= 1;
        end else begin
            run_sync <= {run_sync[0], run};
            pending <= {pending[0], launch_enable};
            drained <= !(launch_enable || |pending);
        end
    end
endmodule
