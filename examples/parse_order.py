from fpga_fix_protocol_parser import decode_intent, parse_message
from fpga_fix_protocol_parser.vectors import build_rtl_vectors

wire = next(vector.wire for vector in build_rtl_vectors() if vector.name == "limit_buy")
message = parse_message(wire)
intent = decode_intent(message)

print(f"type={message.msg_type} symbol={intent.symbol} side={intent.side.value}")
print(f"quantity={intent.quantity} price={intent.price}")
