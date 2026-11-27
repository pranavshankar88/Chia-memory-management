module toy_alu_tb;
    logic [7:0] a;
    logic [7:0] b;
    logic [1:0] op;
    logic [8:0] y;
    integer failures;

    toy_alu dut(.a(a), .b(b), .op(op), .y(y));

    task automatic check(input logic [7:0] lhs, input logic [7:0] rhs,
                         input logic [1:0] operation, input logic [8:0] expected);
        begin
            a = lhs;
            b = rhs;
            op = operation;
            #1;
            if (y !== expected) begin
                $display("FAIL a=%0d b=%0d op=%0d got=%0d expected=%0d",
                         a, b, op, y, expected);
                failures = failures + 1;
            end
        end
    endtask

    initial begin
        failures = 0;
        check(8'd7, 8'd5, 2'd0, 9'd12);
        check(8'd7, 8'd5, 2'd1, 9'd2);
        check(8'hAA, 8'h0F, 2'd2, 9'h0A5);
        check(8'hAA, 8'h0F, 2'd3, 9'h00A);
        check(8'hFF, 8'h01, 2'd0, 9'h100);
        if (failures == 0) $display("PASS toy_alu 5 vectors");
        else $display("FAIL toy_alu failures=%0d", failures);
        $finish;
    end
endmodule
