"""Byte-accurate FIX order-entry parsing for software and RTL verification."""

from .codec import (
    DuplicatePolicy,
    ParserConfig,
    UnknownTagPolicy,
    decode_intent,
    parse_message,
)
from .errors import FailureCode, FailureTelemetry, FixProtocolError
from .fix import OrderIntent, order_intent, parse_fix
from .model import (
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
from .session import SessionConfig, SessionDecision, SessionEvent, SessionValidator
from .stream import FixStreamDecoder, StreamResult

__all__ = [
    "CancelRequest",
    "DuplicatePolicy",
    "FailureCode",
    "FailureTelemetry",
    "Field",
    "FixMessage",
    "FixProtocolError",
    "FixStreamDecoder",
    "FixedPrice",
    "NewOrderSingle",
    "OrderEntryIntent",
    "OrderIntent",
    "OrderType",
    "ParserConfig",
    "ReplaceRequest",
    "SessionConfig",
    "SessionDecision",
    "SessionEvent",
    "SessionValidator",
    "Side",
    "StreamResult",
    "TimeInForce",
    "UnknownTagPolicy",
    "decode_intent",
    "order_intent",
    "parse_fix",
    "parse_message",
]
