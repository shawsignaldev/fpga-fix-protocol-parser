from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum

from .errors import FailureCode, FixProtocolError
from .model import (
    MAX_PRICE_ATOMS,
    PRICE_SCALE,
    PRICE_SCALE_DIGITS,
    CancelRequest,
    Field,
    FixedPrice,
    FixMessage,
    NewOrderSingle,
    OrderEntryIntent,
    OrderType,
    ReplaceRequest,
    Side,
    TimeInForce,
)

SOH = 0x01
SUPPORTED_BEGIN_STRINGS = frozenset(
    {"FIX.4.0", "FIX.4.1", "FIX.4.2", "FIX.4.3", "FIX.4.4", "FIXT.1.1"}
)
KNOWN_TAGS = frozenset(
    {
        8,
        9,
        10,
        11,
        21,
        34,
        35,
        38,
        40,
        41,
        43,
        44,
        49,
        52,
        54,
        55,
        56,
        58,
        59,
        60,
        99,
        122,
    }
)
STRUCTURAL_TAGS = frozenset({8, 9, 10, 35})
_TIMESTAMP_RE = re.compile(r"\A(\d{8})-(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?\Z", re.ASCII)
_SYMBOL_RE = re.compile(r"\A[A-Z0-9][A-Z0-9./-]{0,31}\Z", re.ASCII)
_IDENTIFIER_RE = re.compile(r"\A[!-~]{1,64}\Z", re.ASCII)


class DuplicatePolicy(str, Enum):
    REJECT = "reject"
    KEEP_FIRST = "keep_first"
    KEEP_LAST = "keep_last"
    ALLOW_IDENTICAL = "allow_identical"


class UnknownTagPolicy(str, Enum):
    ALLOW = "allow"
    REJECT = "reject"


@dataclass(frozen=True, slots=True)
class ParserConfig:
    max_message_bytes: int = 16_384
    max_fields: int = 128
    max_tag_digits: int = 6
    max_value_bytes: int = 1024
    duplicate_policy: DuplicatePolicy = DuplicatePolicy.REJECT
    unknown_tag_policy: UnknownTagPolicy = UnknownTagPolicy.ALLOW

    def __post_init__(self) -> None:
        for name in ("max_message_bytes", "max_fields", "max_tag_digits", "max_value_bytes"):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be positive")


def _fail(
    code: FailureCode,
    message: str,
    *,
    tag: int | None = None,
    offset: int | None = None,
    expected: str | None = None,
    actual: str | None = None,
) -> FixProtocolError:
    return FixProtocolError(
        code,
        message,
        tag=tag,
        offset=offset,
        expected=expected,
        actual=actual,
    )


def _split_fields(raw: bytes, config: ParserConfig) -> tuple[Field, ...]:
    if not raw.endswith(b"\x01"):
        raise _fail(FailureCode.MISSING_TRAILER, "FIX message must end with SOH")
    fields: list[Field] = []
    start = 0
    for part in raw[:-1].split(b"\x01"):
        if len(fields) >= config.max_fields:
            raise _fail(
                FailureCode.TOO_MANY_FIELDS, "field count exceeds configured bound", offset=start
            )
        if b"=" not in part:
            raise _fail(FailureCode.MALFORMED_FIELD, "field lacks '=' separator", offset=start)
        tag_raw, value_raw = part.split(b"=", 1)
        if not tag_raw or not tag_raw.isdigit() or (len(tag_raw) > 1 and tag_raw.startswith(b"0")):
            raise _fail(
                FailureCode.INVALID_TAG, "tag must be a canonical ASCII integer", offset=start
            )
        if len(tag_raw) > config.max_tag_digits:
            raise _fail(
                FailureCode.TAG_TOO_LONG, "tag exceeds configured digit bound", offset=start
            )
        tag = int(tag_raw)
        if not value_raw:
            raise _fail(
                FailureCode.EMPTY_VALUE, "field value cannot be empty", tag=tag, offset=start
            )
        if len(value_raw) > config.max_value_bytes:
            raise _fail(
                FailureCode.VALUE_TOO_LONG,
                "field value exceeds configured bound",
                tag=tag,
                offset=start,
            )
        if any(byte < 0x20 or byte > 0x7E for byte in value_raw):
            raise _fail(
                FailureCode.INVALID_ASCII,
                "field value must be visible ASCII",
                tag=tag,
                offset=start,
            )
        try:
            value = value_raw.decode("ascii")
        except UnicodeDecodeError as error:
            raise _fail(
                FailureCode.INVALID_ASCII, "field value must be ASCII", tag=tag, offset=start
            ) from error
        fields.append(Field(tag, value, start))
        start += len(part) + 1
    return tuple(fields)


def _canonical_uint(value: str, *, tag: int, maximum: int = (1 << 63) - 1) -> int:
    if not value.isascii() or not value.isdigit() or (len(value) > 1 and value[0] == "0"):
        raise _fail(
            FailureCode.INVALID_INTEGER, "value must be a canonical unsigned integer", tag=tag
        )
    parsed = int(value)
    if parsed <= 0 or parsed > maximum:
        raise _fail(
            FailureCode.INVALID_INTEGER, "integer is outside the supported positive range", tag=tag
        )
    return parsed


def _price(value: str, *, tag: int) -> FixedPrice:
    if not value.isascii() or not re.fullmatch(r"(?:0|[1-9]\d*)(?:\.\d+)?", value, re.ASCII):
        raise _fail(
            FailureCode.INVALID_PRICE, "price must use canonical unsigned decimal notation", tag=tag
        )
    whole_text, separator, fraction_text = value.partition(".")
    if len(fraction_text) > PRICE_SCALE_DIGITS:
        raise _fail(
            FailureCode.INVALID_PRICE, "price has more than eight fractional digits", tag=tag
        )
    whole = int(whole_text)
    fraction = int(fraction_text.ljust(PRICE_SCALE_DIGITS, "0")) if separator else 0
    if whole > MAX_PRICE_ATOMS // PRICE_SCALE:
        raise _fail(
            FailureCode.NUMERIC_OVERFLOW, "price exceeds signed 64-bit fixed-point range", tag=tag
        )
    atoms = whole * PRICE_SCALE + fraction
    if atoms > MAX_PRICE_ATOMS:
        raise _fail(
            FailureCode.NUMERIC_OVERFLOW, "price exceeds signed 64-bit fixed-point range", tag=tag
        )
    if atoms <= 0:
        raise _fail(FailureCode.INVALID_PRICE, "price must be positive", tag=tag)
    return FixedPrice(atoms)


def _timestamp(value: str, *, tag: int) -> datetime:
    matched = _TIMESTAMP_RE.fullmatch(value)
    if matched is None:
        raise _fail(
            FailureCode.INVALID_TIMESTAMP, "timestamp must be FIX UTC timestamp format", tag=tag
        )
    date_text, hour, minute, second, fraction = matched.groups()
    try:
        parsed = datetime.strptime(date_text + hour + minute + second, "%Y%m%d%H%M%S").replace(
            tzinfo=timezone.utc
        )
    except ValueError as error:
        raise _fail(
            FailureCode.INVALID_TIMESTAMP, "timestamp contains an invalid date or time", tag=tag
        ) from error
    microseconds = int((fraction or "").ljust(6, "0"))
    return parsed.replace(microsecond=microseconds)


def _required(message: FixMessage, tag: int) -> str:
    value = message.get(tag)
    if value is None:
        raise _fail(FailureCode.MISSING_REQUIRED_TAG, f"required tag {tag} is missing", tag=tag)
    return value


def _enum_value(mapping: dict[str, object], value: str, *, tag: int, label: str):
    parsed = mapping.get(value)
    if parsed is None:
        raise _fail(FailureCode.INVALID_VALUE, f"unsupported {label}", tag=tag, actual=value)
    return parsed


def _symbol(message: FixMessage) -> str:
    value = _required(message, 55)
    if _SYMBOL_RE.fullmatch(value) is None:
        raise _fail(
            FailureCode.INVALID_VALUE, "symbol must be 1-32 canonical ASCII characters", tag=55
        )
    return value


def _identifier(message: FixMessage, tag: int) -> str:
    value = _required(message, tag)
    if _IDENTIFIER_RE.fullmatch(value) is None:
        raise _fail(
            FailureCode.INVALID_VALUE, "identifier must be 1-64 visible ASCII characters", tag=tag
        )
    return value


def parse_message(
    data: bytes | bytearray | memoryview, config: ParserConfig | None = None
) -> FixMessage:
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("FIX wire input must be bytes-like")
    raw = bytes(data)
    active = config or ParserConfig()
    if len(raw) > active.max_message_bytes:
        raise _fail(
            FailureCode.MESSAGE_TOO_LARGE,
            "message exceeds configured byte bound",
            actual=str(len(raw)),
        )
    fields = _split_fields(raw, active)
    if len(fields) < 4:
        raise _fail(
            FailureCode.MALFORMED_FIELD, "message is missing required header or trailer fields"
        )
    if fields[0].tag != 8 or fields[1].tag != 9 or fields[2].tag != 35:
        raise _fail(FailureCode.FIELD_ORDER, "tags 8, 9, and 35 must be first, second, and third")
    if fields[-1].tag != 10:
        raise _fail(FailureCode.MISSING_TRAILER, "tag 10 must be the final field")
    begin_string = fields[0].value
    if begin_string not in SUPPORTED_BEGIN_STRINGS:
        raise _fail(
            FailureCode.UNSUPPORTED_VERSION,
            "unsupported FIX BeginString",
            tag=8,
            actual=begin_string,
        )
    body_length_text = fields[1].value
    if not body_length_text.isdigit() or (len(body_length_text) > 1 and body_length_text[0] == "0"):
        raise _fail(
            FailureCode.INVALID_BODY_LENGTH,
            "BodyLength must be a canonical unsigned integer",
            tag=9,
        )
    body_length = int(body_length_text)
    first_end = raw.index(b"\x01") + 1
    second_end = raw.index(b"\x01", first_end) + 1
    trailer_start = raw.rfind(b"10=")
    actual_body_length = trailer_start - second_end
    if body_length != actual_body_length:
        raise _fail(
            FailureCode.BODY_LENGTH_MISMATCH,
            "BodyLength does not match byte-accurate payload length",
            tag=9,
            expected=str(actual_body_length),
            actual=str(body_length),
        )
    checksum_text = fields[-1].value
    if len(checksum_text) != 3 or not checksum_text.isascii() or not checksum_text.isdigit():
        raise _fail(
            FailureCode.INVALID_CHECKSUM_FORMAT,
            "CheckSum must contain exactly three ASCII digits",
            tag=10,
        )
    checksum = int(checksum_text)
    expected_checksum = sum(raw[:trailer_start]) % 256
    if checksum != expected_checksum:
        raise _fail(
            FailureCode.CHECKSUM_MISMATCH,
            "CheckSum does not match modulo-256 byte sum",
            tag=10,
            expected=str(expected_checksum),
            actual=str(checksum),
        )
    selected: dict[int, str] = {}
    for field in fields:
        if active.unknown_tag_policy is UnknownTagPolicy.REJECT and field.tag not in KNOWN_TAGS:
            raise _fail(
                FailureCode.UNKNOWN_TAG,
                "tag is not in the supported dictionary",
                tag=field.tag,
                offset=field.offset,
            )
        previous = selected.get(field.tag)
        if previous is not None:
            if field.tag in STRUCTURAL_TAGS:
                raise _fail(
                    FailureCode.DUPLICATE_TAG,
                    "structural tag must be unique",
                    tag=field.tag,
                    offset=field.offset,
                )
            policy = active.duplicate_policy
            if policy is DuplicatePolicy.REJECT:
                raise _fail(
                    FailureCode.DUPLICATE_TAG,
                    "duplicate tag is not permitted",
                    tag=field.tag,
                    offset=field.offset,
                )
            if policy is DuplicatePolicy.ALLOW_IDENTICAL and previous != field.value:
                raise _fail(
                    FailureCode.DUPLICATE_TAG,
                    "duplicate values differ",
                    tag=field.tag,
                    offset=field.offset,
                )
            if policy is DuplicatePolicy.KEEP_LAST:
                selected[field.tag] = field.value
        else:
            selected[field.tag] = field.value
    return FixMessage(
        begin_string,
        body_length,
        fields[2].value,
        checksum,
        fields,
        tuple(selected.items()),
        raw,
    )


_SIDE_MAP = {"1": Side.BUY, "2": Side.SELL, "5": Side.SELL_SHORT, "6": Side.SELL_SHORT_EXEMPT}
_ORDER_TYPE_MAP = {
    "1": OrderType.MARKET,
    "2": OrderType.LIMIT,
    "3": OrderType.STOP,
    "4": OrderType.STOP_LIMIT,
}
_TIF_MAP = {
    "0": TimeInForce.DAY,
    "1": TimeInForce.GOOD_TILL_CANCEL,
    "3": TimeInForce.IMMEDIATE_OR_CANCEL,
    "4": TimeInForce.FILL_OR_KILL,
    "6": TimeInForce.GOOD_TILL_DATE,
}


def _common_order(message: FixMessage) -> tuple[str, Side, datetime]:
    symbol = _symbol(message)
    side = _enum_value(_SIDE_MAP, _required(message, 54), tag=54, label="side")
    transact_time = _timestamp(_required(message, 60), tag=60)
    assert isinstance(side, Side)
    return symbol, side, transact_time


def _order_terms(
    message: FixMessage,
) -> tuple[int, OrderType, TimeInForce, FixedPrice | None, FixedPrice | None]:
    quantity = _canonical_uint(_required(message, 38), tag=38, maximum=(1 << 32) - 1)
    order_type = _enum_value(_ORDER_TYPE_MAP, _required(message, 40), tag=40, label="order type")
    time_in_force = _enum_value(_TIF_MAP, message.get(59, "0"), tag=59, label="time in force")
    assert isinstance(order_type, OrderType)
    assert isinstance(time_in_force, TimeInForce)
    price = (
        _price(_required(message, 44), tag=44)
        if order_type in {OrderType.LIMIT, OrderType.STOP_LIMIT}
        else None
    )
    stop_price = (
        _price(_required(message, 99), tag=99)
        if order_type in {OrderType.STOP, OrderType.STOP_LIMIT}
        else None
    )
    return quantity, order_type, time_in_force, price, stop_price


def decode_intent(message: FixMessage) -> OrderEntryIntent:
    if message.msg_type == "D":
        symbol, side, transact_time = _common_order(message)
        quantity, order_type, tif, price, stop_price = _order_terms(message)
        return NewOrderSingle(
            _identifier(message, 11),
            symbol,
            side,
            quantity,
            order_type,
            tif,
            price,
            stop_price,
            transact_time,
        )
    if message.msg_type == "F":
        symbol, side, transact_time = _common_order(message)
        return CancelRequest(
            _identifier(message, 11), _identifier(message, 41), symbol, side, transact_time
        )
    if message.msg_type == "G":
        symbol, side, transact_time = _common_order(message)
        quantity, order_type, tif, price, stop_price = _order_terms(message)
        return ReplaceRequest(
            _identifier(message, 11),
            _identifier(message, 41),
            symbol,
            side,
            quantity,
            order_type,
            tif,
            price,
            stop_price,
            transact_time,
        )
    raise _fail(
        FailureCode.UNSUPPORTED_MESSAGE_TYPE,
        "typed decoder supports NewOrderSingle, Cancel, and Replace only",
        tag=35,
        actual=message.msg_type,
    )
