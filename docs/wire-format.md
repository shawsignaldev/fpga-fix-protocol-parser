# Wire Format and Parser Policies

## Framing

The strict parser accepts `bytes`, `bytearray`, or `memoryview`. Fields are `tag=value<SOH>`, where SOH is exactly byte `0x01`. Tags are canonical positive decimal identifiers without signs or leading zeros. Values must be nonempty visible ASCII, which deliberately excludes embedded SOH, NUL, controls, and non-ASCII confusables.

Every complete frame must satisfy these invariants:

1. `BeginString(8)` is the first field and identifies `FIX.4.0` through `FIX.4.4` or `FIXT.1.1`.
2. `BodyLength(9)` is the second field and is the exact byte count from immediately after its SOH through the SOH immediately before `CheckSum(10)`.
3. `MsgType(35)` is the first body field.
4. `CheckSum(10)` is final, consists of exactly three ASCII digits, and equals the modulo-256 sum of every byte before tag 10.

Pipe delimiters are never accepted by `parse_message`. They are supported only by the original `parse_fix` compatibility helper, which does not claim byte-accurate validation.

## Resource Bounds

`ParserConfig` defaults to 16,384 message bytes, 128 fields, six tag digits, and 1,024 value bytes. All limits are checked before unbounded allocation or semantic conversion. The stream decoder uses the same message limit and a separately bounded carry buffer.

## Duplicate Tags

The default is fail-closed rejection. Callers may explicitly choose:

- `KEEP_FIRST`: retain the first value for keyed lookup while preserving every field in the ordered field tuple.
- `KEEP_LAST`: retain the final value for keyed lookup.
- `ALLOW_IDENTICAL`: accept repeated tags only when every value is identical.

Typed intent decoding should normally retain the default rejection policy. Repeating fields are not modeled by this order-entry subset.

## Unknown Tags

The default allows unknown tags and retains them in the parsed message so a venue extension does not silently disappear. `UnknownTagPolicy.REJECT` constrains the input to this repository's documented tag dictionary. Allowing an unknown tag does not make it semantically trusted; typed decoding reads only its explicit schema.

## Typed Messages

The Python decoder supports:

| Message | Type | Required semantic tags |
| --- | --- | --- |
| NewOrderSingle | `D` | `11, 55, 54, 38, 40, 60`; `44` for limit; `99` for stop |
| OrderCancelRequest | `F` | `11, 41, 55, 54, 60` |
| OrderCancelReplaceRequest | `G` | Cancel identifiers plus quantity and order terms |

Sides are buy (`1`), sell (`2`), sell short (`5`), and sell short exempt (`6`). Order types are market (`1`), limit (`2`), stop (`3`), and stop-limit (`4`). Time-in-force values are day (`0`), good-till-cancel (`1`), immediate-or-cancel (`3`), fill-or-kill (`4`), and good-till-date (`6`).
