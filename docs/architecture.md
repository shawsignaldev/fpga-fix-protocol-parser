# Architecture

## Boundaries

The package separates protocol work into narrow stages:

1. `codec.parse_message` validates immutable wire bytes and produces an ordered `FixMessage`.
2. `codec.decode_intent` converts only supported order-entry schemas into typed immutable intents.
3. `stream.FixStreamDecoder` finds complete frames across arbitrary chunks and emits parse failures without hiding discarded bytes.
4. `session.SessionValidator` applies sender, target, and expected-sequence policy without mutating state on rejection.
5. `reporting.write_report_pair` renders deterministic machine and human views, then publishes both or restores the previous pair.
6. `vectors` owns the reproducible hardware corpus.
7. `rtl/fix_order_entry_parser.sv` implements the bounded order subset as a ready/valid state machine.

```mermaid
flowchart LR
    B[Byte chunks] --> S[Bounded stream decoder]
    S --> W[Wire validator]
    W --> M[Immutable FIX message]
    M --> Q[Session policy]
    M --> I[Typed intent decoder]
    I --> R[JSON and Markdown report]
    I --> V[Golden vector generator]
    V --> H[RTL parser testbench]
```

## Determinism

No parser path depends on locale, floating-point conversion, wall-clock time, randomized hashing, or unordered serialization. Fields retain wire order and offsets. JSON keys are sorted, Markdown rows use sorted keys, and vectors have stable names and one byte per hexadecimal line.

## Error Handling

Protocol failures use `FixProtocolError` with a stable `FailureCode` and immutable `FailureTelemetry`. Telemetry may include the tag, byte offset, expected value, and actual value. Stream parsing returns failures alongside successful messages so malformed input cannot disappear. Session rejection returns events and leaves the expected sequence unchanged.

## Compatibility

The initial public Python surface exposed `OrderIntent`, `parse_fix`, and `order_intent`. Those names and their pipe-delimited behavior remain in `fix.py` and are re-exported. The initial `fix_protocol_parser_boundary` RTL module also remains available; it is explicitly a compatibility delimiter boundary, not the verified order parser.
