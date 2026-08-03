`timescale 1ns/1ps

// Compatibility boundary retained for consumers of the initial public module.
// New integrations should use fix_order_entry_parser.sv.
module fix_protocol_parser_boundary #(
    parameter DATA_WIDTH = 8,
    parameter TAG_WIDTH = 16
)(
    input  wire                  clk,
    input  wire                  rst,
    input  wire                  byte_valid,
    input  wire [DATA_WIDTH-1:0] byte_data,
    output wire                  field_valid,
    output wire [TAG_WIDTH-1:0]  field_tag
);
    assign field_valid = byte_valid && (byte_data == 8'h3d);
    assign field_tag = {TAG_WIDTH{1'b0}};
endmodule
