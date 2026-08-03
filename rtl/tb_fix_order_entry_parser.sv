`timescale 1ns/1ps

module tb_fix_order_entry_parser;
    localparam int MAX_MESSAGE_BYTES = 512;
    localparam int MAX_SYMBOL_BYTES = 8;

    logic clk = 1'b0;
    logic rst_n = 1'b0;
    logic in_valid = 1'b0;
    logic in_ready;
    logic [7:0] in_data = '0;
    logic event_valid;
    logic event_ready = 1'b0;
    logic intent_valid;
    logic [3:0] status;
    logic [7:0] msg_type;
    logic [2:0] side;
    logic [31:0] quantity;
    logic [63:0] price_atoms;
    logic [MAX_SYMBOL_BYTES*8-1:0] symbol;
    logic [31:0] msg_seq_num;
    logic [7:0] memory [0:MAX_MESSAGE_BYTES-1];
    integer failures = 0;

    always #5 clk = ~clk;

    fix_order_entry_parser #(
        .MAX_MESSAGE_BYTES(MAX_MESSAGE_BYTES),
        .MAX_FIELDS(32),
        .MAX_SYMBOL_BYTES(MAX_SYMBOL_BYTES),
        .MAX_NUMERIC_DIGITS(12),
        .PRICE_SCALE_DIGITS(4)
    ) dut (
        .clk,
        .rst_n,
        .in_valid,
        .in_ready,
        .in_data,
        .event_valid,
        .event_ready,
        .intent_valid,
        .status,
        .msg_type,
        .side,
        .quantity,
        .price_atoms,
        .symbol,
        .msg_seq_num
    );

    task automatic send_vector(input string filename, input integer length);
        integer index;
        begin
            $readmemh(filename, memory, 0, length - 1);
            for (index = 0; index < length; index = index + 1) begin
                @(negedge clk);
                in_data = memory[index];
                in_valid = 1'b1;
                while (!in_ready) begin
                    @(negedge clk);
                end
                @(posedge clk);
            end
            @(negedge clk);
            in_valid = 1'b0;
            in_data = '0;
        end
    endtask

    task automatic expect_event(
        input logic expected_valid,
        input logic [3:0] expected_status,
        input logic [2:0] expected_side,
        input logic [31:0] expected_quantity,
        input logic [63:0] expected_price,
        input logic [MAX_SYMBOL_BYTES*8-1:0] expected_symbol
    );
        logic [3:0] held_status;
        logic [63:0] held_price;
        integer cycles;
        begin
            cycles = 0;
            while (!event_valid && cycles < 20) begin
                @(posedge clk);
                cycles = cycles + 1;
            end
            if (!event_valid) begin
                $error("timed out waiting for event");
                failures = failures + 1;
            end else begin
                held_status = status;
                held_price = price_atoms;
                repeat (3) begin
                    @(posedge clk);
                    if (!event_valid || in_ready || status != held_status || price_atoms != held_price) begin
                        $error("event changed while backpressured");
                        failures = failures + 1;
                    end
                end
                if (intent_valid !== expected_valid || status !== expected_status) begin
                    $error("event mismatch valid=%0d status=%0d", intent_valid, status);
                    failures = failures + 1;
                end
                if (expected_valid && (
                    msg_type !== 8'h44 || side !== expected_side || quantity !== expected_quantity ||
                    price_atoms !== expected_price || symbol !== expected_symbol
                )) begin
                    $error("intent payload mismatch");
                    failures = failures + 1;
                end
                @(negedge clk);
                event_ready = 1'b1;
                @(posedge clk);
                @(negedge clk);
                event_ready = 1'b0;
            end
        end
    endtask

    initial begin
        repeat (3) @(posedge clk);
        rst_n = 1'b1;

        send_vector("vectors/limit_buy.hex", 91);
        expect_event(1'b1, 4'd0, 3'd1, 32'd100, 64'd1255000, 64'h000000004e564441);

        send_vector("vectors/market_sell.hex", 76);
        expect_event(1'b1, 4'd0, 3'd2, 32'd50, 64'd0, 64'h0000000000004d55);

        send_vector("vectors/bad_checksum.hex", 70);
        expect_event(1'b0, 4'd4, 3'd0, 32'd0, 64'd0, 64'd0);

        send_vector("vectors/unsupported_type.hex", 56);
        expect_event(1'b0, 4'd6, 3'd0, 32'd0, 64'd0, 64'd0);

        send_vector("vectors/price_overflow.hex", 72);
        expect_event(1'b0, 4'd8, 3'd0, 32'd0, 64'd0, 64'd0);

        send_vector("vectors/noncanonical_tag.hex", 57);
        expect_event(1'b0, 4'd1, 3'd0, 32'd0, 64'd0, 64'd0);

        send_vector("vectors/noncanonical_quantity.hex", 58);
        expect_event(1'b0, 4'd7, 3'd0, 32'd0, 64'd0, 64'd0);

        send_vector("vectors/price_48bit_max.hex", 97);
        expect_event(1'b1, 4'd0, 3'd1, 32'd1, 64'd281474976710655, 64'h000000004e564441);

        send_vector("vectors/price_48bit_overflow.hex", 76);
        expect_event(1'b0, 4'd8, 3'd0, 32'd0, 64'd0, 64'd0);

        if (failures != 0) begin
            $fatal(1, "%0d RTL checks failed", failures);
        end
        $display("PASS: all RTL golden vectors matched");
        $finish;
    end
endmodule
