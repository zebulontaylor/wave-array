`timescale 1ns/1ps

// Four-column drain for ws4_m2_array4. load_d requests a snapshot on the
// next edge. The first column reaches out_sum eight edges after the snapshot.
module ws4_m2_fast_drain (
    input  logic        clk,
    input  logic        rst,
    input  logic        load_d,
    input  logic [63:0] col_s,
    input  logic [59:0] col_c,
    output logic        out_valid,
    output logic [1:0]  out_col,
    output logic [15:0] out_sum
);
    logic [30:0] slot_q [0:3];
    wire [3:0] load_q [0:3];

    // A local select register drives at most eight muxes. Keeping the muxes
    // intact avoids the two select loads per bit of a NAND/OR implementation.
    for (genvar k = 0; k < 4; k++) begin : gen_slot
        wire [30:0] snapshot = {col_s[16*k +: 16], col_c[15*k +: 15]};
        wire [30:0] shifted;
        if (k == 3)
            assign shifted = slot_q[k];
        else
            assign shifted = slot_q[k+1];

        for (genvar group = 0; group < 4; group++) begin : gen_select
`ifdef WS4_M2_TOP_MAPPED
            (* keep = "true" *) sky130_fd_sc_hd__dfxtp_2 u_load (
                .CLK(clk), .D(load_d), .Q(load_q[k][group])
            );
`else
            logic select_q;
            always_ff @(posedge clk)
                select_q <= load_d;
            assign load_q[k][group] = select_q;
`endif
        end

        wire [30:0] next_slot;
        for (genvar b = 0; b < 31; b++) begin : gen_bit
`ifdef WS4_M2_TOP_MAPPED
            (* keep = "true" *) sky130_fd_sc_hd__mux2_1 u_mux (
                .A0(shifted[b]), .A1(snapshot[b]), .S(load_q[k][b/8]), .X(next_slot[b])
            );
`else
            assign next_slot[b] = load_q[k][b/8] ? snapshot[b] : shifted[b];
`endif
        end
        always_ff @(posedge clk)
            slot_q[k] <= next_slot;
    end

    // A new snapshot takes priority over the remaining columns in the drain.
    logic [3:0] valid_q;
    logic [1:0] column_q;
    always_ff @(posedge clk) begin
        if (rst)
            valid_q <= 4'b0;
        else if (load_q[0][0])
            valid_q <= 4'b1111;
        else
            valid_q <= {1'b0, valid_q[3:1]};
        column_q <= load_q[0][0] ? 2'b0 : column_q + 2'd1;
    end

    // Each stage replaces two bits of the pending operands with final sum
    // bits. The carry into bit 16 is discarded for the modulo-2^16 result.
    wire [15:0] s [0:8];
    wire [15:0] c [0:8];
    wire        carry [0:8];
    wire        valid [0:8];
    wire [1:0]  column [0:8];
    assign s[0] = slot_q[0][30:15];
    assign c[0] = {slot_q[0][14:0], 1'b0};
    assign carry[0] = 1'b0;
    assign valid[0] = valid_q[0];
    assign column[0] = column_q;

    for (genvar i = 0; i < 8; i++) begin : gen_cpa
        localparam integer LSB = 2*i;
        wire [2:0] pair = {1'b0, s[i][LSB +: 2]} + {1'b0, c[i][LSB +: 2]} + {2'b0, carry[i]};
        logic [15:0] sum_q, pending_c_q;
        logic        carry_q, stage_valid_q;
        logic [1:0]  stage_column_q;
        always_ff @(posedge clk) begin
            sum_q <= s[i];
            sum_q[LSB +: 2] <= pair[1:0];
            pending_c_q <= c[i];
            carry_q <= pair[2];
            stage_valid_q <= !rst && valid[i];
            stage_column_q <= column[i];
        end
        assign s[i+1] = sum_q;
        assign c[i+1] = pending_c_q;
        assign carry[i+1] = carry_q;
        assign valid[i+1] = stage_valid_q;
        assign column[i+1] = stage_column_q;
    end

    assign out_valid = valid[8];
    assign out_col = column[8];
    assign out_sum = s[8];
endmodule
