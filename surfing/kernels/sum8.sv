`timescale 1ns/1ps

module sum8 (
    input  logic [31:0] data,
    output logic [6:0]  total
);
    assign total = ((data[3:0]   + data[7:4])   + (data[11:8]  + data[15:12]))
                 + ((data[19:16] + data[23:20]) + (data[27:24] + data[31:28]));
endmodule
