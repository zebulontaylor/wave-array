// Independent ledger of the last four accepted requests, indexed by age.
// A request remains live until the edge after its 240-clock deadline.
module key4_schedule (
    input wire clk, rst, in_valid,
    input wire [7:0] in_tag,
    input wire [9:0] delta0
);
    wire in_ready, out_valid, failed;
    wire [4:0] degree;
    wire [7:0] out_tag, pending_tag;
    wire [1:0] phase, next_slot, skew;
    wire [3:0] launch, done;
    wire [9:0] tag0, tag1, tag2, tag3;
    wire [4:0] round0, round1, round2, round3;
    wire valid0, valid1, valid2, valid3, finish1, finish2, finish3;
    wire update0, update1, update2, update3;
    wire [66:0] occupied;
    wire available, eligible0, eligible3, promote1;
    wire [9:0] delta1;
    wire [4:0] deg0, deg1, deg2, deg3, spare0, spare1, spare2, spare3;

    fec_key4 dut (.clk, .rst, .in_valid, .in_tag, .syndromes(300'd0),
                  .in_ready, .out_valid, .out_tag, .degree, .failed, .pending_tag, .phase,
                  .next_slot, .skew, .launch, .done, .tag0, .tag1, .tag2,
                  .tag3, .round0, .round1, .round2, .round3, .valid0,
                  .valid1, .valid2, .valid3, .finish1, .finish2, .finish3,
                  .update0, .update1, .update2, .update3, .occupied, .available,
                  .deg0, .deg1, .deg2, .deg3, .spare0, .spare1, .spare2, .spare3,
                  .eligible0, .eligible3, .promote1, .delta1, .delta0);

    reg initialized = 0;
    reg [7:0] age [0:3];
    reg [9:0] tag [0:3];
    reg [1:0] tick, next_id;
    wire ready = !rst && age[0] >= 67;
    wire accept = ready && in_valid;
    wire [1:0] wait_time = next_id - tick;
    function automatic [7:0] older(input [7:0] x);
        older = x >= 240 ? 241 : x + 1'b1;
    endfunction

    always @(posedge clk) begin
        initialized <= 1;
        if (rst) begin
            tick <= 0;
            next_id <= 0;
            for (integer i = 0; i < 4; i++) age[i] <= 241;
        end else begin
            tick <= tick + 1'b1;
            next_id <= next_id + accept;
            age[0] <= accept ? 0 : older(age[0]);
            if (accept) tag[0] <= {wait_time,in_tag};
            for (integer i = 1; i < 4; i++) begin
                age[i] <= older(accept ? age[i-1] : age[i]);
                if (accept) tag[i] <= tag[i-1];
            end
        end
    end

    // Independent unsubstituted degree equation. round1 already names
    // n+1 on update, so a promotion writes n+1 minus the old degree.
    reg [4:0] level0, level1, level2, level3, held_level;
    always @(posedge clk) begin
        level0 <= launch[0] ? 0 : deg3;
        level1 <= deg0;
        level2 <= (update1 && delta1 != 0 && {deg1,1'b0} < {1'b0,round1})
                ? round1 - deg1 : deg1;
        level3 <= deg2;
        if (finish3) held_level <= deg3;
    end

    wire [3:0] expected_launch [0:3];
    wire [3:0] expected_stage [0:3];
    wire [3:0] expected_done [0:3];
    wire [3:0] expected_finish [0:3];
    for (genvar i = 0; i < 4; i++) begin : job
        wire [1:0] delay = tag[i][9:8];
        wire [1:0] id = next_id - 1 - i;
        wire [7:0] elapsed = age[i] - delay - 1'b1;
        wire [5:0] step = elapsed[7:2];
        wire [1:0] lane = elapsed[1:0];
        wire waiting = age[i] <= delay;
        wire active = !waiting && elapsed < 236;
        wire finished = !waiting && !active && age[i] <= 240;
        assign expected_launch[i] = waiting ? 4'b1 << (delay-age[i][1:0]) : 0;
        assign expected_stage[i] = active ? 4'b1 << lane : 0;
        assign expected_done[i] = finished ? 4'b1 << (240-age[i]) : 0;
        assign expected_finish[i] = step == 58 ? expected_stage[i] : 0;
        if (i != 0) begin : spacing
            always @* if (initialized && age[i] < 241)
                assert ({1'b0,age[i-1]} + 9'd68 <= age[i]);
        end
        always @* if (initialized) begin
            assert (age[i] <= 241);
            if (age[i] <= 240)
                assert (tick == (id-delay+age[i][1:0]+2'd1));
            if (waiting)
                assert ({skew,pending_tag} == tag[i]);
            if (finished)
                assert (out_tag == tag[i][7:0]);
            if (active) begin
                case (lane)
                    0: begin
                        assert (tag0 == tag[i] && update0 == !step[0]);
                        assert (round0 == ((step + 1'b1) >> 1));
                    end
                    1: begin
                        assert (tag1 == tag[i] && update1 == !step[0]);
                        assert (round1 == (step[5:1] + 1'b1));
                    end
                    2: begin
                        assert (tag2 == tag[i] && update2 == !step[0]);
                        assert (round2 == (step[5:1] + 1'b1));
                    end
                    3: begin
                        assert (tag3 == tag[i] && update3 == step[0]);
                        assert (round3 == (step[5:1] + 1'b1));
                    end
                endcase
            end
        end
    end

    wire [3:0] stages = expected_stage[0] | expected_stage[1] |
                        expected_stage[2] | expected_stage[3];
    wire [3:0] ending = expected_finish[0] | expected_finish[1] |
                        expected_finish[2] | expected_finish[3];
    wire [3:0] queue = expected_done[0] | expected_done[1] |
                       expected_done[2] | expected_done[3];
    always @* begin
        if (!initialized)
            assume (rst);
        if (initialized) begin
            assert (in_ready == ready);
            assert (available == (age[0] >= 67));
            assert (occupied == (67'b1 << age[0]));
            if (valid0) assert (level0 == deg0);
            if (valid1) assert (level1 == deg1);
            if (valid2) assert (level2 == deg2);
            if (valid3) assert (level3 == deg3);
            if (done != 0) begin
                assert (degree == held_level);
                assert (failed == (held_level > 15));
            end
            if (valid0) begin
                assert ({1'b0,deg0} + spare0 == round0);
                assert (eligible0 == (spare0 >= deg0));
            end
            if (valid1) begin
                assert ({1'b0,deg1} + spare1 == round1);
                assert (promote1 == (update1 && delta1 != 0 && deg1 < spare1));
            end
            if (valid2)
                assert ({1'b0,deg2} + spare2 == round2);
            if (valid3) begin
                assert ({1'b0,deg3} + spare3 == round3);
                assert (eligible3 == (spare3 >= deg3));
            end
            assert (next_slot == next_id && phase == tick);
            assert (launch == (expected_launch[0] | expected_launch[1] |
                               expected_launch[2] | expected_launch[3]));
            assert ({valid3,valid2,valid1,valid0} == stages);
            assert ({finish3,finish2,finish1} == ending[3:1]);
            assert (done == queue && out_valid == queue[0]);
            assert (!(finish3 && launch[0]));
        end
    end
endmodule
