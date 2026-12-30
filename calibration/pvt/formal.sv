`timescale 1ns/1ps

// Judge a request from its external history, independent of the DUT's
// counters and candidate mask. Index zero holds the most recent input.
module pvt_check (
    input ref_clk, rst, recalibrate, clk_locked, drained,
    input [3:0] taps,
    output probe, clk_req, run, fault, correct_decision,
    output [3:0] clk_code
);
    wave_clock_pvt dut (.*);

    logic [223:0] history;
    logic [54:0] pulse;
    logic [3:0] lock, idle, last_code, expected;
    logic stopped, requested_stop, was_rst, was_req, was_run, was_fault;

    always_ff @(posedge ref_clk) begin
        history <= {history[219:0], taps};
        pulse <= {pulse[53:0], probe};
        lock <= {lock[2:0], clk_locked};
        idle <= {idle[2:0], drained};
        was_rst <= rst;
        was_req <= clk_req;
        was_run <= run;
        was_fault <= fault;
        last_code <= clk_code;
        if (rst || !clk_req) begin
            stopped <= 0;
            requested_stop <= 0;
        end else begin
            if (run && recalibrate) requested_stop <= 1;
            if (was_run && !run && !fault) stopped <= 1;
        end
    end

    // Each hexadecimal digit is the four-bit tap reading at one capture.
    // The last registered reading precedes the request by three clocks.
    wire [39:0] rise = history[4*42 +: 40];
    wire [39:0] fall = history[4*29 +: 40];
    wire [39:0] again = history[4*16 +: 40];
    wire [39:0] back = history[4*3 +: 40];
    always_comb begin
        case (rise)
            40'hffffffffff: expected = 1;
            40'h7fffffffff: expected = 2;
            40'h3fffffffff: expected = 3;
            40'h1fffffffff: expected = 4;
            40'h0fffffffff: expected = 5;
            40'h03ffffffff: expected = 6;
            40'h003fffffff: expected = 7;
            40'h0037ffffff: expected = 8;
            40'h0017ffffff: expected = 9;
            default: expected = 0;
        endcase
        if (history[4*55 +: 4] != 0 || rise != ~fall || rise != again || rise != ~back)
            expected = 0;
    end
    assign correct_decision = expected == 0 ? fault && !clk_req :
                              clk_req && !fault && clk_code == expected;

    always_comb begin
        if (!$initstate && was_rst)
            assert (!clk_req && !run && !probe && !fault && clk_code == 0);
        if (!$initstate && !was_rst) begin
            if (clk_req || was_req) assert (last_code == clk_code && clk_code != 0);
            if (clk_req && !was_req) begin
                assert (pulse == {1'b0, {13{1'b1}}, {13{1'b0}}, {13{1'b1}}, 15'b0});
                assert (idle[2] && !lock[2] && correct_decision);
            end
            if (run) begin
                assert (clk_req && was_req && lock[2] && !fault);
                if (!was_run) assert (idle[2] && idle[3] && lock[3]);
            end
            if (was_run && !run && !fault) assert (requested_stop && !idle[2] && clk_req);
            if (was_req && !clk_req) assert (stopped && lock[2] && idle[2] && !run);
            if (was_fault) assert (fault && !run && clk_req == was_req);
        end
    end
endmodule
