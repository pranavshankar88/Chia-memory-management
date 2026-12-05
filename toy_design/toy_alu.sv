`timescale 1ns/1ps

module toy_alu (
    input  logic [7:0] a,
    input  logic [7:0] b,
    input  logic [1:0] op,
    output logic [8:0] y
);
    always_comb begin
        case (op)
            2'd0: y = {1'b0, a} + {1'b0, b};
            2'd1: y = {1'b0, a} - {1'b0, b};
            2'd2: y = {1'b0, a ^ b};
            default: y = {1'b0, a & b};
        endcase
    end
endmodule
