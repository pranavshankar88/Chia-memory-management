`timescale 1ns/1ps

module toy_alu_exhaustive_tb;
    logic [7:0] a;
    logic [7:0] b;
    logic [1:0] op;
    logic [8:0] y;
    integer failures;
    integer checks;
    integer op_index;
    integer lhs_index;
    integer rhs_index;

    toy_alu dut(.a(a), .b(b), .op(op), .y(y));

    function automatic logic [8:0] reference_result(
        input logic [7:0] lhs,
        input logic [7:0] rhs,
        input logic [1:0] operation
    );
        integer signed wide_result;
        begin
            case (operation)
                2'd0: wide_result = {24'b0, lhs} + {24'b0, rhs};
                2'd1: wide_result = {24'b0, lhs} - {24'b0, rhs};
                2'd2: wide_result = {24'b0, lhs ^ rhs};
                default: wide_result = {24'b0, lhs & rhs};
            endcase
            reference_result = wide_result[8:0];
        end
    endfunction

    initial begin
        $dumpfile("toy_alu_exhaustive.vcd");
        $dumpvars(0, toy_alu_exhaustive_tb);

        failures = 0;
        checks = 0;
        for (op_index = 0; op_index < 4; op_index = op_index + 1) begin
            for (lhs_index = 0; lhs_index < 256; lhs_index = lhs_index + 1) begin
                for (rhs_index = 0; rhs_index < 256; rhs_index = rhs_index + 1) begin
                    a = lhs_index[7:0];
                    b = rhs_index[7:0];
                    op = op_index[1:0];
                    #1;
                    checks = checks + 1;
                    if (y !== reference_result(a, b, op)) begin
                        if (failures < 10)
                            $display(
                                "FAIL a=%0d b=%0d op=%0d got=%0d expected=%0d",
                                a, b, op, y, reference_result(a, b, op)
                            );
                        failures = failures + 1;
                    end
                end
            end
        end

        if (failures == 0)
            $display("PASS toy_alu_exhaustive checks=%0d", checks);
        else
            $display("FAIL toy_alu_exhaustive failures=%0d checks=%0d",
                     failures, checks);
        $finish;
    end
endmodule
