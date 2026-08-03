from __future__ import annotations

from datetime import datetime, timezone

import pytest

from fpga_fix_protocol_parser import (
    CancelRequest,
    FailureCode,
    FixedPrice,
    FixProtocolError,
    NewOrderSingle,
    OrderType,
    ReplaceRequest,
    Side,
    TimeInForce,
    decode_intent,
    parse_message,
)


def test_decodes_new_order_single(new_order_bytes):
    intent = decode_intent(parse_message(new_order_bytes))
    assert isinstance(intent, NewOrderSingle)
    assert intent.cl_ord_id == "ORDER-7"
    assert intent.symbol == "NVDA"
    assert intent.side is Side.BUY
    assert intent.quantity == 100
    assert intent.order_type is OrderType.LIMIT
    assert intent.time_in_force is TimeInForce.DAY
    assert intent.price == FixedPrice(12_550_000_000)
    assert intent.transact_time == datetime(2026, 8, 3, 13, 30, 0, 123456, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("wire", "enum"),
    [("1", Side.BUY), ("2", Side.SELL), ("5", Side.SELL_SHORT), ("6", Side.SELL_SHORT_EXEMPT)],
)
def test_side_values_are_deterministic(fix_builder, wire, enum):
    raw = fix_builder(
        [(35, "D"), (11, "A"), (55, "MU"), (54, wire), (38, 1), (40, 1), (60, "20260803-13:30:00")]
    )
    assert decode_intent(parse_message(raw)).side is enum


@pytest.mark.parametrize(
    ("wire", "enum"),
    [
        ("1", OrderType.MARKET),
        ("2", OrderType.LIMIT),
        ("3", OrderType.STOP),
        ("4", OrderType.STOP_LIMIT),
    ],
)
def test_order_type_values_are_deterministic(fix_builder, wire, enum):
    fields = [(35, "D"), (11, "A"), (55, "MU"), (54, 1), (38, 1), (40, wire)]
    if wire in {"2", "4"}:
        fields.append((44, "1.25"))
    if wire in {"3", "4"}:
        fields.append((99, "1.20"))
    fields.append((60, "20260803-13:30:00"))
    assert decode_intent(parse_message(fix_builder(fields))).order_type is enum


@pytest.mark.parametrize(
    ("wire", "enum"),
    [
        ("0", TimeInForce.DAY),
        ("1", TimeInForce.GOOD_TILL_CANCEL),
        ("3", TimeInForce.IMMEDIATE_OR_CANCEL),
        ("4", TimeInForce.FILL_OR_KILL),
        ("6", TimeInForce.GOOD_TILL_DATE),
    ],
)
def test_time_in_force_values_are_deterministic(fix_builder, wire, enum):
    raw = fix_builder(
        [
            (35, "D"),
            (11, "A"),
            (55, "MU"),
            (54, 1),
            (38, 1),
            (40, 1),
            (59, wire),
            (60, "20260803-13:30:00"),
        ]
    )
    assert decode_intent(parse_message(raw)).time_in_force is enum


@pytest.mark.parametrize("wire", ["0", "-1", "+1", " 1", "1 ", "1.0", "1e2", "01"])
def test_quantity_requires_canonical_positive_integer(fix_builder, wire):
    raw = fix_builder(
        [(35, "D"), (11, "A"), (55, "MU"), (54, 1), (38, wire), (40, 1), (60, "20260803-13:30:00")]
    )
    with pytest.raises(FixProtocolError) as caught:
        decode_intent(parse_message(raw))
    assert caught.value.code is FailureCode.INVALID_INTEGER


@pytest.mark.parametrize("wire", ["1", "1.0", "0.00000001", "92233720368.54775807"])
def test_price_uses_exact_eight_decimal_fixed_point(fix_builder, wire):
    raw = fix_builder(
        [
            (35, "D"),
            (11, "A"),
            (55, "MU"),
            (54, 1),
            (38, 1),
            (40, 2),
            (44, wire),
            (60, "20260803-13:30:00"),
        ]
    )
    intent = decode_intent(parse_message(raw))
    assert intent.price is not None
    assert intent.price.to_wire() == wire.rstrip("0").rstrip(".") if "." in wire else wire


@pytest.mark.parametrize(
    "wire",
    [
        "0",
        "-1",
        "+1",
        ".1",
        "1.",
        "01",
        "1.000000001",
        "92233720368.54775808",
        "NaN",
        "Infinity",
        "1e2",
    ],
)
def test_price_rejects_noncanonical_nonpositive_or_overflow(fix_builder, wire):
    raw = fix_builder(
        [
            (35, "D"),
            (11, "A"),
            (55, "MU"),
            (54, 1),
            (38, 1),
            (40, 2),
            (44, wire),
            (60, "20260803-13:30:00"),
        ]
    )
    with pytest.raises(FixProtocolError) as caught:
        decode_intent(parse_message(raw))
    assert caught.value.code in {FailureCode.INVALID_PRICE, FailureCode.NUMERIC_OVERFLOW}


@pytest.mark.parametrize("missing", [11, 55, 54, 38, 40, 60])
def test_new_order_requires_each_semantic_field(fix_builder, missing):
    fields = [
        (35, "D"),
        (11, "A"),
        (55, "MU"),
        (54, 1),
        (38, 1),
        (40, 1),
        (60, "20260803-13:30:00"),
    ]
    raw = fix_builder([(tag, value) for tag, value in fields if tag != missing])
    with pytest.raises(FixProtocolError) as caught:
        decode_intent(parse_message(raw))
    assert caught.value.code is FailureCode.MISSING_REQUIRED_TAG
    assert caught.value.telemetry.tag == missing


@pytest.mark.parametrize("order_type", ["2", "4"])
def test_limit_orders_require_price(fix_builder, order_type):
    fields = [
        (35, "D"),
        (11, "A"),
        (55, "MU"),
        (54, 1),
        (38, 1),
        (40, order_type),
        (60, "20260803-13:30:00"),
    ]
    if order_type == "4":
        fields.append((99, "1.00"))
    with pytest.raises(FixProtocolError) as caught:
        decode_intent(parse_message(fix_builder(fields)))
    assert caught.value.telemetry.tag == 44


@pytest.mark.parametrize("order_type", ["3", "4"])
def test_stop_orders_require_stop_price(fix_builder, order_type):
    fields = [
        (35, "D"),
        (11, "A"),
        (55, "MU"),
        (54, 1),
        (38, 1),
        (40, order_type),
        (60, "20260803-13:30:00"),
    ]
    if order_type == "4":
        fields.append((44, "1.00"))
    with pytest.raises(FixProtocolError) as caught:
        decode_intent(parse_message(fix_builder(fields)))
    assert caught.value.telemetry.tag == 99


def test_decodes_cancel_request(fix_builder):
    raw = fix_builder(
        [
            (35, "F"),
            (11, "CANCEL-2"),
            (41, "ORDER-1"),
            (55, "NVDA"),
            (54, 2),
            (60, "20260803-14:00:00"),
        ]
    )
    intent = decode_intent(parse_message(raw))
    assert isinstance(intent, CancelRequest)
    assert intent.cl_ord_id == "CANCEL-2"
    assert intent.orig_cl_ord_id == "ORDER-1"
    assert intent.side is Side.SELL


@pytest.mark.parametrize("missing", [11, 41, 55, 54, 60])
def test_cancel_requires_semantic_fields(fix_builder, missing):
    fields = [(35, "F"), (11, "C"), (41, "O"), (55, "NVDA"), (54, 1), (60, "20260803-14:00:00")]
    with pytest.raises(FixProtocolError) as caught:
        decode_intent(
            parse_message(fix_builder([(tag, value) for tag, value in fields if tag != missing]))
        )
    assert caught.value.telemetry.tag == missing


def test_decodes_replace_request(fix_builder):
    raw = fix_builder(
        [
            (35, "G"),
            (11, "REPLACE-2"),
            (41, "ORDER-1"),
            (55, "NVDA"),
            (54, 1),
            (38, 75),
            (40, 2),
            (44, "126.25"),
            (59, 3),
            (60, "20260803-14:01:00"),
        ]
    )
    intent = decode_intent(parse_message(raw))
    assert isinstance(intent, ReplaceRequest)
    assert intent.orig_cl_ord_id == "ORDER-1"
    assert intent.quantity == 75
    assert intent.price == FixedPrice(12_625_000_000)


@pytest.mark.parametrize("msg_type", ["0", "8", "A", "Z", "AA"])
def test_typed_decoder_rejects_unsupported_message_types(fix_builder, msg_type):
    raw = fix_builder([(35, msg_type), (11, "A")])
    with pytest.raises(FixProtocolError) as caught:
        decode_intent(parse_message(raw))
    assert caught.value.code is FailureCode.UNSUPPORTED_MESSAGE_TYPE


@pytest.mark.parametrize(
    "wire",
    [
        "20260803-13:30:00",
        "20260803-13:30:00.1",
        "20260803-13:30:00.123",
        "20260803-13:30:00.123456",
    ],
)
def test_accepts_canonical_utc_timestamps(fix_builder, wire):
    raw = fix_builder([(35, "D"), (11, "A"), (55, "MU"), (54, 1), (38, 1), (40, 1), (60, wire)])
    assert decode_intent(parse_message(raw)).transact_time.tzinfo is timezone.utc


@pytest.mark.parametrize(
    "wire",
    [
        "2026-08-03",
        "20260803 13:30:00",
        "20260803-13:30",
        "20260803-25:00:00",
        "20260803-13:30:00.",
        "20260803-13:30:00.1234567",
    ],
)
def test_rejects_noncanonical_utc_timestamps(fix_builder, wire):
    raw = fix_builder([(35, "D"), (11, "A"), (55, "MU"), (54, 1), (38, 1), (40, 1), (60, wire)])
    with pytest.raises(FixProtocolError) as caught:
        decode_intent(parse_message(raw))
    assert caught.value.code is FailureCode.INVALID_TIMESTAMP


@pytest.mark.parametrize("symbol", ["NVDA", "BRK.B", "RDS-A", "ESZ6", "A/B"])
def test_accepts_bounded_visible_ascii_symbols(fix_builder, symbol):
    raw = fix_builder(
        [(35, "D"), (11, "A"), (55, symbol), (54, 1), (38, 1), (40, 1), (60, "20260803-13:30:00")]
    )
    assert decode_intent(parse_message(raw)).symbol == symbol


@pytest.mark.parametrize("symbol", [" NVDA", "NVDA ", "N VDA", "NVDA*", "A" * 33])
def test_rejects_invalid_or_unbounded_symbols(fix_builder, symbol):
    raw = fix_builder(
        [(35, "D"), (11, "A"), (55, symbol), (54, 1), (38, 1), (40, 1), (60, "20260803-13:30:00")]
    )
    with pytest.raises(FixProtocolError) as caught:
        decode_intent(parse_message(raw))
    assert caught.value.code is FailureCode.INVALID_VALUE
