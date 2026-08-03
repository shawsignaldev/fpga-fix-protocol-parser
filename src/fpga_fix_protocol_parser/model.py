from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import TypeAlias

PRICE_SCALE_DIGITS = 8
PRICE_SCALE = 10**PRICE_SCALE_DIGITS
MAX_PRICE_ATOMS = (1 << 63) - 1


class Side(str, Enum):
    BUY = "buy"
    SELL = "sell"
    SELL_SHORT = "sell_short"
    SELL_SHORT_EXEMPT = "sell_short_exempt"


class OrderType(str, Enum):
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"
    STOP_LIMIT = "stop_limit"


class TimeInForce(str, Enum):
    DAY = "day"
    GOOD_TILL_CANCEL = "good_till_cancel"
    IMMEDIATE_OR_CANCEL = "immediate_or_cancel"
    FILL_OR_KILL = "fill_or_kill"
    GOOD_TILL_DATE = "good_till_date"


@dataclass(frozen=True, slots=True)
class FixedPrice:
    atoms: int

    def __post_init__(self) -> None:
        if not 0 < self.atoms <= MAX_PRICE_ATOMS:
            raise ValueError("price atoms must fit a positive signed 64-bit value")

    def to_wire(self) -> str:
        whole, fraction = divmod(self.atoms, PRICE_SCALE)
        if fraction == 0:
            return str(whole)
        return f"{whole}.{fraction:0{PRICE_SCALE_DIGITS}d}".rstrip("0")

    def __str__(self) -> str:
        return self.to_wire()


@dataclass(frozen=True, slots=True)
class Field:
    tag: int
    value: str
    offset: int


@dataclass(frozen=True, slots=True)
class FixMessage:
    begin_string: str
    body_length: int
    msg_type: str
    checksum: int
    fields: tuple[Field, ...]
    selected_fields: tuple[tuple[int, str], ...]
    raw: bytes

    def __getitem__(self, tag: int) -> str:
        for field_tag, value in self.selected_fields:
            if field_tag == tag:
                return value
        raise KeyError(tag)

    def get(self, tag: int, default: str | None = None) -> str | None:
        try:
            return self[tag]
        except KeyError:
            return default

    def get_all(self, tag: int) -> tuple[str, ...]:
        return tuple(field.value for field in self.fields if field.tag == tag)


@dataclass(frozen=True, slots=True)
class NewOrderSingle:
    cl_ord_id: str
    symbol: str
    side: Side
    quantity: int
    order_type: OrderType
    time_in_force: TimeInForce
    price: FixedPrice | None
    stop_price: FixedPrice | None
    transact_time: datetime


@dataclass(frozen=True, slots=True)
class CancelRequest:
    cl_ord_id: str
    orig_cl_ord_id: str
    symbol: str
    side: Side
    transact_time: datetime


@dataclass(frozen=True, slots=True)
class ReplaceRequest:
    cl_ord_id: str
    orig_cl_ord_id: str
    symbol: str
    side: Side
    quantity: int
    order_type: OrderType
    time_in_force: TimeInForce
    price: FixedPrice | None
    stop_price: FixedPrice | None
    transact_time: datetime


OrderEntryIntent: TypeAlias = NewOrderSingle | CancelRequest | ReplaceRequest
