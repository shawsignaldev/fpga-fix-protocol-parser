`timescale 1ns/1ps

module fix_order_entry_parser #(
    parameter integer MAX_MESSAGE_BYTES = 1024,
    parameter integer MAX_FIELDS = 64,
    parameter integer MAX_SYMBOL_BYTES = 8,
    parameter integer MAX_NUMERIC_DIGITS = 12,
    parameter integer PRICE_SCALE_DIGITS = 4
) (
    input  wire                                  clk,
    input  wire                                  rst_n,
    input  wire                                  in_valid,
    output wire                                  in_ready,
    input  wire [7:0]                            in_data,
    output reg                                   event_valid,
    input  wire                                  event_ready,
    output reg                                   intent_valid,
    output reg  [3:0]                            status,
    output reg  [7:0]                            msg_type,
    output reg  [2:0]                            side,
    output reg  [31:0]                           quantity,
    output reg  [63:0]                           price_atoms,
    output reg  [MAX_SYMBOL_BYTES*8-1:0]         symbol,
    output reg  [31:0]                           msg_seq_num
);
    localparam [3:0] STATUS_OK              = 4'd0;
    localparam [3:0] STATUS_MALFORMED       = 4'd1;
    localparam [3:0] STATUS_FIELD_ORDER     = 4'd2;
    localparam [3:0] STATUS_BODY_LENGTH     = 4'd3;
    localparam [3:0] STATUS_CHECKSUM        = 4'd4;
    localparam [3:0] STATUS_REQUIRED        = 4'd5;
    localparam [3:0] STATUS_UNSUPPORTED_MSG = 4'd6;
    localparam [3:0] STATUS_NUMERIC         = 4'd7;
    localparam [3:0] STATUS_OVERFLOW        = 4'd8;
    localparam [3:0] STATUS_SYMBOL_LENGTH   = 4'd9;
    localparam [3:0] STATUS_MESSAGE_LENGTH  = 4'd10;
    localparam [63:0] MAX_PRICE_WHOLE       = 64'd28147497671;
    localparam [63:0] MAX_PRICE_ATOMS       = 64'd281474976710655;
    localparam [31:0] MAX_MESSAGE_BYTES_U   = MAX_MESSAGE_BYTES;
    localparam [15:0] MAX_FIELDS_U          = MAX_FIELDS;
    localparam [15:0] MAX_SYMBOL_BYTES_U    = MAX_SYMBOL_BYTES;
    localparam [7:0] MAX_NUMERIC_DIGITS_U   = MAX_NUMERIC_DIGITS;

    reg in_value;
    reg [31:0] tag_accumulator;
    reg [7:0] tag_digits;
    reg tag_leading_zero;
    reg [31:0] current_tag;
    reg [15:0] value_length;
    reg [15:0] field_count;
    reg [31:0] message_bytes;
    reg [7:0] checksum_accumulator;
    reg [15:0] checksum_value;
    reg [31:0] declared_body_length;
    reg [31:0] observed_body_length;
    reg body_active;
    reg [63:0] numeric_accumulator;
    reg [7:0] numeric_digits;
    reg numeric_leading_zero;
    reg [63:0] price_whole;
    reg [31:0] price_fraction;
    reg [2:0] price_fraction_digits;
    reg price_decimal_seen;
    reg price_whole_leading_zero;
    reg begin_string_match;
    reg seen_msg_type;
    reg seen_cl_ord_id;
    reg seen_symbol;
    reg seen_side;
    reg seen_quantity;
    reg seen_order_type;
    reg seen_price;
    reg [7:0] order_type;
    reg [3:0] pending_status;

    wire accepted_byte = in_valid && in_ready;
    assign in_ready = rst_n && !event_valid;

    initial begin
        if (MAX_MESSAGE_BYTES < 32) $fatal(1, "MAX_MESSAGE_BYTES must be at least 32");
        if (MAX_FIELDS < 4) $fatal(1, "MAX_FIELDS must be at least 4");
        if (MAX_SYMBOL_BYTES < 1 || MAX_SYMBOL_BYTES > 32)
            $fatal(1, "MAX_SYMBOL_BYTES must be in [1, 32]");
        if (MAX_NUMERIC_DIGITS < 1 || MAX_NUMERIC_DIGITS > 19)
            $fatal(1, "MAX_NUMERIC_DIGITS must be in [1, 19]");
        if (PRICE_SCALE_DIGITS != 4) $fatal(1, "this core implements a four-decimal price scale");
    end

    function automatic [7:0] begin_string_byte(input [15:0] index);
        begin
            case (index)
                16'd0: begin_string_byte = "F";
                16'd1: begin_string_byte = "I";
                16'd2: begin_string_byte = "X";
                16'd3: begin_string_byte = ".";
                16'd4: begin_string_byte = "4";
                16'd5: begin_string_byte = ".";
                16'd6: begin_string_byte = "4";
                default: begin_string_byte = 8'h00;
            endcase
        end
    endfunction

    function automatic [63:0] fraction_multiplier(input [2:0] digits);
        begin
            case (digits)
                3'd0: fraction_multiplier = 64'd10000;
                3'd1: fraction_multiplier = 64'd1000;
                3'd2: fraction_multiplier = 64'd100;
                3'd3: fraction_multiplier = 64'd10;
                default: fraction_multiplier = 64'd1;
            endcase
        end
    endfunction

    reg [3:0] terminal_status;
    always @* begin
        terminal_status = pending_status;
        if (terminal_status == STATUS_OK && field_count < 16'd3)
            terminal_status = STATUS_FIELD_ORDER;
        if (terminal_status == STATUS_OK && declared_body_length != observed_body_length)
            terminal_status = STATUS_BODY_LENGTH;
        if (terminal_status == STATUS_OK && (value_length != 16'd3 || checksum_value[7:0] != checksum_accumulator))
            terminal_status = STATUS_CHECKSUM;
        if (terminal_status == STATUS_OK && (!seen_msg_type || !seen_cl_ord_id || !seen_symbol ||
            !seen_side || !seen_quantity || !seen_order_type || (order_type == "2" && !seen_price)))
            terminal_status = STATUS_REQUIRED;
        if (terminal_status == STATUS_OK && msg_type != "D")
            terminal_status = STATUS_UNSUPPORTED_MSG;
    end

    task automatic clear_message_state;
        begin
            in_value <= 1'b0;
            tag_accumulator <= 32'd0;
            tag_digits <= 8'd0;
            tag_leading_zero <= 1'b0;
            current_tag <= 32'd0;
            value_length <= 16'd0;
            field_count <= 16'd0;
            message_bytes <= 32'd0;
            checksum_accumulator <= 8'd0;
            checksum_value <= 16'd0;
            declared_body_length <= 32'd0;
            observed_body_length <= 32'd0;
            body_active <= 1'b0;
            numeric_accumulator <= 64'd0;
            numeric_digits <= 8'd0;
            numeric_leading_zero <= 1'b0;
            price_whole <= 64'd0;
            price_fraction <= 32'd0;
            price_fraction_digits <= 3'd0;
            price_decimal_seen <= 1'b0;
            price_whole_leading_zero <= 1'b0;
            begin_string_match <= 1'b1;
            seen_msg_type <= 1'b0;
            seen_cl_ord_id <= 1'b0;
            seen_symbol <= 1'b0;
            seen_side <= 1'b0;
            seen_quantity <= 1'b0;
            seen_order_type <= 1'b0;
            seen_price <= 1'b0;
            order_type <= 8'd0;
            pending_status <= STATUS_OK;
            msg_type <= 8'd0;
            side <= 3'd0;
            quantity <= 32'd0;
            price_atoms <= 64'd0;
            symbol <= {MAX_SYMBOL_BYTES*8{1'b0}};
            msg_seq_num <= 32'd0;
        end
    endtask

    always @(posedge clk) begin
        if (!rst_n) begin
            event_valid <= 1'b0;
            intent_valid <= 1'b0;
            status <= STATUS_OK;
            clear_message_state();
        end else if (event_valid && event_ready) begin
            event_valid <= 1'b0;
            intent_valid <= 1'b0;
            status <= STATUS_OK;
            clear_message_state();
        end else if (accepted_byte) begin
            message_bytes <= message_bytes + 1'b1;
            if (message_bytes >= MAX_MESSAGE_BYTES_U && pending_status == STATUS_OK)
                pending_status <= STATUS_MESSAGE_LENGTH;

            if (!(in_value && current_tag == 32'd10))
                checksum_accumulator <= checksum_accumulator + in_data;

            if (body_active && !(in_value && current_tag == 32'd10))
                observed_body_length <= observed_body_length + 1'b1;

            if (!in_value) begin
                if (in_data >= "0" && in_data <= "9") begin
                    if (tag_digits >= 8'd9) begin
                        if (pending_status == STATUS_OK) pending_status <= STATUS_OVERFLOW;
                    end else begin
                        tag_accumulator <= tag_accumulator * 32'd10 +
                            {24'd0, (in_data - 8'h30)};
                        tag_digits <= tag_digits + 1'b1;
                        if (tag_digits == 0 && in_data == "0") tag_leading_zero <= 1'b1;
                    end
                end else if (in_data == "=" && tag_digits != 0) begin
                    current_tag <= tag_accumulator;
                    in_value <= 1'b1;
                    value_length <= 16'd0;
                    numeric_accumulator <= 64'd0;
                    numeric_digits <= 8'd0;
                    numeric_leading_zero <= 1'b0;
                    price_whole <= 64'd0;
                    price_fraction <= 32'd0;
                    price_fraction_digits <= 3'd0;
                    price_decimal_seen <= 1'b0;
                    price_whole_leading_zero <= 1'b0;
                    begin_string_match <= 1'b1;
                    if ((field_count == 0 && tag_accumulator != 8) ||
                        (field_count == 1 && tag_accumulator != 9) ||
                        (field_count == 2 && tag_accumulator != 35)) begin
                        if (pending_status == STATUS_OK) pending_status <= STATUS_FIELD_ORDER;
                    end
                    if (tag_leading_zero && tag_digits > 1 && pending_status == STATUS_OK)
                        pending_status <= STATUS_MALFORMED;
                    if (tag_accumulator == 10) begin
                        checksum_accumulator <= checksum_accumulator + in_data - 8'd158;
                        if (body_active) observed_body_length <= observed_body_length - 2;
                    end
                end else begin
                    if (pending_status == STATUS_OK) pending_status <= STATUS_MALFORMED;
                end
            end else if (in_data != 8'h01) begin
                value_length <= value_length + 1'b1;
                case (current_tag)
                    8: begin
                        if (in_data != begin_string_byte(value_length)) begin_string_match <= 1'b0;
                    end
                    9, 34, 38: begin
                        if (in_data < "0" || in_data > "9" || numeric_digits >= MAX_NUMERIC_DIGITS_U ||
                            (numeric_digits != 0 && numeric_leading_zero)) begin
                            if (pending_status == STATUS_OK) pending_status <= STATUS_NUMERIC;
                        end else if (numeric_accumulator > 64'h1999999999999999) begin
                            if (pending_status == STATUS_OK) pending_status <= STATUS_OVERFLOW;
                        end else begin
                            numeric_accumulator <= numeric_accumulator * 64'd10 +
                                {56'd0, (in_data - 8'h30)};
                            numeric_digits <= numeric_digits + 1'b1;
                            if (numeric_digits == 0 && in_data == "0") numeric_leading_zero <= 1'b1;
                        end
                    end
                    10: begin
                        if (in_data < "0" || in_data > "9" || value_length >= 3) begin
                            if (pending_status == STATUS_OK) pending_status <= STATUS_CHECKSUM;
                        end else begin
                            checksum_value <= checksum_value * 16'd10 +
                                {8'd0, (in_data - 8'h30)};
                        end
                    end
                    35: if (value_length == 0) msg_type <= in_data;
                    54: if (value_length == 0) side <= in_data[2:0];
                    40: if (value_length == 0) order_type <= in_data;
                    55: begin
                        if (value_length >= MAX_SYMBOL_BYTES_U) begin
                            if (pending_status == STATUS_OK) pending_status <= STATUS_SYMBOL_LENGTH;
                        end else begin
                            symbol <= (symbol << 8) |
                                {{(MAX_SYMBOL_BYTES*8-8){1'b0}}, in_data};
                        end
                    end
                    44: begin
                        if (in_data == "." && !price_decimal_seen && value_length != 0) begin
                            price_decimal_seen <= 1'b1;
                        end else if (in_data < "0" || in_data > "9") begin
                            if (pending_status == STATUS_OK) pending_status <= STATUS_NUMERIC;
                        end else if (!price_decimal_seen) begin
                            if (price_whole_leading_zero || price_whole > (MAX_PRICE_WHOLE / 10) ||
                                (price_whole == (MAX_PRICE_WHOLE / 10) && (in_data - "0") > (MAX_PRICE_WHOLE % 10))) begin
                                if (pending_status == STATUS_OK) pending_status <= STATUS_OVERFLOW;
                            end else begin
                                price_whole <= price_whole * 64'd10 +
                                    {56'd0, (in_data - 8'h30)};
                                if (value_length == 0 && in_data == "0") price_whole_leading_zero <= 1'b1;
                            end
                        end else if (price_fraction_digits >= 3'd4) begin
                            if (pending_status == STATUS_OK) pending_status <= STATUS_NUMERIC;
                        end else begin
                            price_fraction <= price_fraction * 32'd10 +
                                {24'd0, (in_data - 8'h30)};
                            price_fraction_digits <= price_fraction_digits + 1'b1;
                        end
                    end
                    default: begin end
                endcase
            end else begin
                if (value_length == 0 && pending_status == STATUS_OK)
                    pending_status <= STATUS_MALFORMED;
                case (current_tag)
                    8: if (value_length != 7 || !begin_string_match) begin
                        if (pending_status == STATUS_OK) pending_status <= STATUS_MALFORMED;
                    end
                    9: begin
                        declared_body_length <= numeric_accumulator[31:0];
                        observed_body_length <= 32'd0;
                        body_active <= 1'b1;
                    end
                    11: seen_cl_ord_id <= 1'b1;
                    34: msg_seq_num <= numeric_accumulator[31:0];
                    35: begin
                        seen_msg_type <= 1'b1;
                        if (value_length != 1 && pending_status == STATUS_OK)
                            pending_status <= STATUS_MALFORMED;
                    end
                    38: begin
                        quantity <= numeric_accumulator[31:0];
                        seen_quantity <= 1'b1;
                        if ((numeric_accumulator == 0 || numeric_accumulator > 64'hffffffff) && pending_status == STATUS_OK)
                            pending_status <= STATUS_OVERFLOW;
                    end
                    40: begin
                        seen_order_type <= 1'b1;
                        if (value_length != 1 || (order_type != "1" && order_type != "2")) begin
                            if (pending_status == STATUS_OK) pending_status <= STATUS_NUMERIC;
                        end
                    end
                    44: begin
                        seen_price <= 1'b1;
                        if ((price_decimal_seen && price_fraction_digits == 0) ||
                            (price_whole == 0 && price_fraction == 0)) begin
                            if (pending_status == STATUS_OK) pending_status <= STATUS_NUMERIC;
                        end else if (price_whole > MAX_PRICE_WHOLE ||
                            (price_whole == MAX_PRICE_WHOLE &&
                             {32'd0, price_fraction} * fraction_multiplier(price_fraction_digits) >
                                 (MAX_PRICE_ATOMS % 64'd10000))) begin
                            if (pending_status == STATUS_OK) pending_status <= STATUS_OVERFLOW;
                        end else begin
                            price_atoms <= price_whole * 64'd10000 +
                                {32'd0, price_fraction} * fraction_multiplier(price_fraction_digits);
                        end
                    end
                    54: begin
                        seen_side <= 1'b1;
                        if (value_length != 1 || (side != 3'd1 && side != 3'd2)) begin
                            if (pending_status == STATUS_OK) pending_status <= STATUS_NUMERIC;
                        end
                    end
                    55: seen_symbol <= 1'b1;
                    10: begin
                        event_valid <= 1'b1;
                        status <= terminal_status;
                        intent_valid <= terminal_status == STATUS_OK;
                        body_active <= 1'b0;
                    end
                    default: begin end
                endcase
                if (field_count >= MAX_FIELDS_U && pending_status == STATUS_OK)
                    pending_status <= STATUS_MESSAGE_LENGTH;
                field_count <= field_count + 1'b1;
                in_value <= 1'b0;
                tag_accumulator <= 32'd0;
                tag_digits <= 8'd0;
                tag_leading_zero <= 1'b0;
                current_tag <= 32'd0;
            end
        end
    end
endmodule
