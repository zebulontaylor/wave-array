module interleaved (
    input logic ref_clk, tile_clk, rst, recalibrate, acknowledge,
    input logic [1:0] taps,
    output logic released
);
    logic [1:0] clk_code, previous_code;
    logic clk_req, run, drained, launch_enable, probe, fault, clk_locked;

    wave_clock control (.*);
    wave_clock_bridge bridge (.*);

    // The source can take any number of global steps to follow a request.
    // It retains lock until release. The fault test covers unexpected loss.
    always @($global_clock) begin
        if (rst) clk_locked <= 0;
        else if (acknowledge) clk_locked <= clk_req;
        previous_code <= clk_code;
    end

    // Every enabled tile edge launches a word. Its result is consumed on
    // the third following tile edge, even if run has crossed low by then.
    logic [2:0] pending;
    always @(posedge tile_clk) begin
        if (rst) pending <= 0;
        else pending <= {pending[1:0], launch_enable};
    end

    logic filled;
    always @($global_clock) begin
        if (rst) filled <= 0;
        else if (&pending) filled <= 1;
    end
    assign released = filled && !clk_req && !clk_locked && drained;

    always_comb if (!rst) begin
        assert (drained == (pending == 0));
        assert (!(run || launch_enable || |pending) || (clk_req && clk_locked));
        assert (!clk_req || (clk_code != 0 && clk_code == previous_code));
        assert (!fault || !run);
    end
endmodule
