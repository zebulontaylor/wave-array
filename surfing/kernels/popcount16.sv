`timescale 1ns/1ps

module popcount16 (
    input  logic [15:0] data,
    output logic [4:0]  count
);
    always_comb begin
        count = '0;
        for (int i = 0; i < 16; i++)
            count = count + data[i];
    end
endmodule
