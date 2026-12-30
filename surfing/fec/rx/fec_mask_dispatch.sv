// Hold completed keys when a stalled receiver owns all three mask slots.
// Once a key launches, its entire 68-beat evaluation runs without stalls.
module fec_mask_dispatch #(parameter integer SLOTS = 7) (
    input wire clk, rst, key_valid, retire,
    input wire [309:0] key,
    output wire launch,
    output wire [309:0] coefficients,
    output wire fault
);
    reg [309:0] pending [0:SLOTS-1];
    reg [2:0] head, tail;
    reg [3:0] waiting;
    reg [1:0] masks;
    reg [6:0] cooldown;
    assign launch = waiting != 0 && masks < 3 && cooldown == 0;
    assign coefficients = pending[head];
    assign fault = (retire && masks == 0) || (key_valid && waiting == SLOTS);

    always @(posedge clk) begin
        if (rst) begin
            head <= 0;
            tail <= 0;
            waiting <= 0;
            masks <= 0;
            cooldown <= 0;
        end else begin
            if (key_valid) begin
                pending[tail] <= key;
                tail <= tail == SLOTS-1 ? 0 : tail + 1'b1;
            end
            if (launch) begin
                head <= head == SLOTS-1 ? 0 : head + 1'b1;
                cooldown <= 67;
            end else if (cooldown != 0)
                cooldown <= cooldown - 1'b1;
            if (key_valid != launch)
                waiting <= key_valid ? waiting + 1'b1 : waiting - 1'b1;
            if (launch != retire)
                masks <= launch ? masks + 1'b1 : masks - 1'b1;
        end
    end

`ifdef FORMAL
    // The outer receiver reserves one of SLOTS entries per accepted word.
    // Abstract the solve latency, and let a consumer keep a mask forever.
    reg initialized = 0;
    reg [3:0] outstanding;
    always @(posedge clk) begin
        initialized <= 1;
        if (rst)
            outstanding <= 0;
        else if (key_valid != retire)
            outstanding <= key_valid ? outstanding + 1'b1 : outstanding - 1'b1;
    end
    always @* begin
        if (!initialized)
            assume(rst);
        else if (!rst) begin
            assume(!key_valid || outstanding < SLOTS || retire);
            assume(!retire || masks != 0);
            assert(outstanding <= SLOTS);
            assert(outstanding == {1'b0, waiting} + masks);
            assert(head < SLOTS && tail < SLOTS && cooldown <= 67);
            assert((head == tail) == (waiting == 0 || waiting == SLOTS));
            assert({1'b0, head} + waiting == tail ||
                   {1'b0, head} + waiting == {1'b0, tail} + SLOTS);
            assert(!launch || (waiting != 0 && masks < 3 && cooldown == 0));
            assert(!fault);
        end
    end
`endif
endmodule
