# FPGA FIX Protocol Parser

A bounded FIX 4.x order-entry parser with a byte-accurate Python golden model and a synthesizable SystemVerilog streaming core. The project treats framing, numeric conversion, session sequencing, and output backpressure as explicit verification boundaries rather than assuming trusted input.

## What It Implements

- Strict SOH-delimited FIX framing with ordered `BeginString(8)`, `BodyLength(9)`, `MsgType(35)`, and final `CheckSum(10)` validation.
- Exact modulo-256 checksum and byte-counted BodyLength verification.
- Configurable duplicate and unknown-tag policies with structured failure telemetry.
- Typed `NewOrderSingle(D)`, `OrderCancelRequest(F)`, and `OrderCancelReplaceRequest(G)` intents.
- Exact eight-decimal signed-64-bit Python prices and a documented four-decimal, 48-bit-magnitude RTL price subset.
- Incremental stream reassembly across arbitrary fragmentation with deterministic recovery telemetry.
- Stateful sender, target, and message-sequence validation without implicit sequence repair.
- A ready/valid RTL parser that holds accepted intents or rejected-message status under backpressure.
- Generated golden vectors shared by Python and a self-checking Icarus testbench.
- Deterministic JSON and Markdown reports published as a transactional pair.

## Quick Start

```powershell
python -m pip install -e ".[dev]"
python -m pytest -q
fix-parser vector --output vectors
python examples/parse_order.py
```

FIX uses the SOH byte (`0x01`), not a printable pipe, on the strict wire API. The `vector` command regenerates the binary golden vectors used by the hardware testbench. The original `parse_fix` and `order_intent` text helpers remain available as compatibility shims for pipe-delimited demonstrations; new integrations should use `parse_message` and `decode_intent`.

## Python Example

```python
from fpga_fix_protocol_parser import decode_intent, parse_message

from fpga_fix_protocol_parser.vectors import build_rtl_vectors

wire = next(vector.wire for vector in build_rtl_vectors() if vector.name == "limit_buy")
intent = decode_intent(parse_message(wire))

print(intent.symbol, intent.price)
```

## Hardware Interface

`rtl/fix_order_entry_parser.sv` consumes one byte per accepted `in_valid && in_ready` transfer. It emits one held `event_valid` result for every terminated message: `intent_valid=1` with normalized fields on success, or `intent_valid=0` with an explicit status code on rejection. The core stalls input while an event is waiting for `event_ready`, which prevents one message from overwriting another.

The hardware subset accepts `FIX.4.4` NewOrderSingle messages with tags `35`, `11`, `55`, `54`, `38`, `40`, optional `34`, and `44` for limit orders. It supports buy/sell, market/limit, an eight-byte symbol by default, unsigned 32-bit quantity, and four fractional price digits. The Python model intentionally supports a broader validated order-entry surface and is the reference used to produce RTL vectors.

## Verification

```powershell
$ruff = 'C:\Users\fiboguapcci\AppData\Local\Temp\shaw-ruff-0.16.1\Scripts\python.exe'
& $ruff -m ruff check .
& $ruff -m ruff format --check .
python -X dev -m pytest -q -W error -p no:cacheprovider
python -m build
python -m twine check dist/*
```

GitHub Actions repeats the Python suite on 3.10 through 3.14, regenerates and diffs the RTL vectors, runs the Icarus testbench, checks invalid parameter guards, and synthesizes the core with Yosys. These are simulation and synthesis checks only; no timing closure, line-rate throughput, exchange certification, or board deployment is claimed.

## Documentation

- [Wire format and policies](docs/wire-format.md)
- [Architecture and data flow](docs/architecture.md)
- [Numeric model](docs/numeric-model.md)
- [RTL interface and status codes](docs/rtl-interface.md)
- [Threat model and limits](docs/threat-model.md)
- [Operations and verification](docs/operations.md)
- [Security policy](SECURITY.md)

## License

MIT
