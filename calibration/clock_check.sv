`timescale 1ns/1ps

// Check each transaction from its port history. Apart from initial reset,
// no sequence of taps, lock, idle or subsequent resets is assumed.
module clock_check (
    input ref_clk, rst, recalibrate, clk_locked, drained,
    input [1:0] taps,
    output probe, clk_req, run, fault,
    output [1:0] clk_code
);
    wave_clock dut (.*);

    logic [16:0] pulse;
    logic [17:0] near_tap, far_tap;
    logic [3:0] lock, idle;
    logic stopped, requested_stop;
    logic was_rst, was_req, was_run, was_fault;
    logic [1:0] last_code;

    function automatic [1:0] pair(input integer i);
        pair = {far_tap[i], near_tap[i]};
    endfunction

    always_ff @(posedge ref_clk) begin
        pulse <= {pulse[15:0], probe};
        near_tap <= {near_tap[16:0], taps[0]};
        far_tap <= {far_tap[16:0], taps[1]};
        lock <= {lock[2:0], clk_locked};
        idle <= {idle[2:0], drained};
        was_rst <= rst;
        was_req <= clk_req;
        was_run <= run;
        was_fault <= fault;
        last_code <= clk_code;

        if (rst || !clk_req) begin
            requested_stop <= 0;
            stopped <= 0;
        end else begin
            if (run && recalibrate) requested_stop <= 1;
            if (was_run && !run && !fault) stopped <= 1;
        end
    end

    always_comb begin
        if (!$initstate && was_rst) begin
            assert (!clk_req && !run && !probe && !fault && clk_code == 0);
        end
        if (!$initstate && !was_rst) begin
            if (clk_req || was_req) assert (last_code == clk_code && clk_code != 0);
            if (clk_req && !was_req) begin
                // Index 0 is one edge ago. A probe edge 17 clocks ago
                // must be followed by 8 high clocks, then 8 low clocks.
                assert (pulse == 17'b0_11111111_00000000);
                assert (pair(17) == 0 && pair(9) == 3 && pair(1) == 0);
                assert (idle[2] && !lock[2]);
                case (clk_code)
                    1: assert (pair(13) == 3 && pair(5) == 0);
                    2: assert (pair(13) == 1 && pair(5) == 2);
                    3: assert (pair(13) == 0 && pair(5) == 3);
                    default: assert (0);
                endcase
            end
            if (run) begin
                assert (clk_req && was_req && lock[2] && !fault);
                if (!was_run) assert (idle[2] && idle[3] && lock[3]);
            end
            if (was_run && !run && !fault)
                assert (requested_stop && !idle[2] && clk_req);
            if (was_req && !clk_req)
                assert (stopped && lock[2] && idle[2] && !run);
            if (was_fault) assert (fault && !run && clk_req == was_req);
        end
    end
endmodule

module bridge_check (
    input tile_clk, rst, run,
    output launch_enable, drained
);
    wave_clock_bridge dut (.*);

    logic past_reset = 0;
    logic [1:0] command;
    logic [1:0] remaining;
    always_ff @(posedge tile_clk) begin
        if (rst) begin
            command <= 0;
            remaining <= 0;
            past_reset <= 1;
        end else begin
            command <= {command[0], run};
            if (launch_enable) remaining <= 3;
            else if (remaining != 0) remaining <= remaining - 1'b1;
        end
    end

    always_comb begin
        if (past_reset) begin
            assert (launch_enable == command[1]);
            assert (drained == (remaining == 0));
        end
    end
endmodule
