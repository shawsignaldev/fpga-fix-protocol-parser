# RTL Interface

## Transfer Rules

An input byte transfers on `in_valid && in_ready` at a rising edge. The producer must keep `in_data` stable while `in_valid && !in_ready`. A completed message produces `event_valid`; the event and every payload/status output remain stable until `event_ready` is sampled high. `in_ready` is low while an event is pending.

`rst_n` is synchronous active-low. Reset discards an incomplete message and any pending event. The core does not infer packet boundaries from idle cycles and has no timeout; tag 10 terminates a frame.

## Successful Intent

`intent_valid=1` means status zero and a validated `FIX.4.4` NewOrderSingle subset. Outputs include message type, side, unsigned quantity, four-decimal price atoms, packed symbol bytes, and optional sequence number. Symbols shift into the least-significant bytes in wire order: `NVDA` is `0x000000004e564441` for the default eight-byte port.

Header tags and parsed integer fields use canonical unsigned decimal notation: no leading zero is allowed on a multi-digit value. This matches the strict Python wire parser for the supported RTL subset.

## Status Codes

| Code | Meaning |
| ---: | --- |
| 0 | Accepted |
| 1 | Malformed field or BeginString |
| 2 | Required header ordering failure |
| 3 | BodyLength mismatch |
| 4 | Checksum format or value failure |
| 5 | Missing required order field |
| 6 | Unsupported message type |
| 7 | Invalid numeric or enum encoding |
| 8 | Numeric overflow |
| 9 | Symbol exceeds configured width |
| 10 | Message or field count exceeds its bound |

## Parameters

Parameter guards execute at elaboration/simulation. The supported ranges are at least 32 message bytes, at least four fields, 1-32 symbol bytes, 1-19 numeric digits, and exactly four price-scale digits. CI proves default elaboration, exercises a rejected invalid setting, and synthesizes the valid core with Yosys.

The core does not implement repeating groups, encrypted/signature fields, FIX session logon/logout behavior, resend recovery, or arbitrary dictionary-driven tags. It is an order-entry parsing block to place behind a transport/session boundary, not a complete exchange gateway.
