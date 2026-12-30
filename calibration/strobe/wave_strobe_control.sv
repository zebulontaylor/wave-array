`timescale 1ns/1ps

// Each preset packs the source period in ps above the three strobe select bits.
module wave_strobe_control #(
    parameter logic [17:0] PRESET1 = 0,
    parameter logic [17:0] PRESET2 = 0,
    parameter logic [17:0] PRESET3 = 0,
    parameter bit EXTRA_DRAIN = 0
) (
    input  logic        ref_clk, rst, recalibrate,
    input  logic [1:0]  taps,
    input  logic        launch_clk, source_parked, source_locked,
    output logic        probe, run, launch_enable, drained, fault,
    output logic        source_req,
    output logic [14:0] period_ps,
    output logic [2:0]  strobe_code
);
    logic clk_req, clock_fault, invalid, bridge_drained;
    logic [1:0] clk_code, settle;
    logic [17:0] preset;
    (* async_reg = "true" *) logic [1:0] parked_sync, locked_sync;

    // The source acknowledges stop only after clk and every delay tap are
    // low. Keep the sensor idle until both status signals confirm that stop.
    wire parked = parked_sync[1] && !locked_sync[1];
    wire acknowledged = source_req ? locked_sync[1] && !parked_sync[1] : !parked;
    assign fault = clock_fault || invalid;

    wave_clock control (
        .ref_clk, .rst, .recalibrate, .taps, .clk_locked(acknowledged),
        .drained, .probe, .clk_code, .clk_req, .run, .fault(clock_fault)
    );
    wave_clock_bridge bridge (
        .tile_clk(launch_clk), .rst, .run, .launch_enable, .drained(bridge_drained)
    );
    // The integrated layout exposes only the source clock. Reserve an
    // extra edge for the capture tree and result path before release.
    if (EXTRA_DRAIN) begin : delayed_release
        // Delay only the idle acknowledgment. A new launch takes the
        // bridge busy on its first edge even when the old drain was high.
        always_ff @(posedge launch_clk) drained <= rst || (bridge_drained && !launch_enable);
    end else begin : direct_release
        assign drained = bridge_drained;
    end

    always_comb begin
        case (clk_code)
            1: preset = PRESET1;
            2: preset = PRESET2;
            3: preset = PRESET3;
            default: preset = 0;
        endcase
    end

    always_ff @(posedge ref_clk) begin
        if (rst) begin
            parked_sync <= 0;
            locked_sync <= '1;
            source_req <= 0;
            period_ps <= 0;
            strobe_code <= 0;
            invalid <= 0;
            settle <= 0;
        end else begin
            parked_sync <= {parked_sync[0], source_parked};
            locked_sync <= {locked_sync[0], source_locked};
            if (!clk_req) begin
                source_req <= 0;
                settle <= 0;
            end else if (!source_req && !invalid) begin
                // clk_req implies a synchronized drain. The bridge cannot
                // admit another word until the new source reports lock.
                if (!parked) settle <= 0;
                else if (settle == 0) begin
                    if (preset[17:3] == 0) invalid <= 1;
                    else begin
                        {period_ps, strobe_code} <= preset;
                        settle <= 1;
                    end
                end else if (settle == 2) source_req <= 1;
                else settle <= 2;
            end
        end
    end
endmodule
