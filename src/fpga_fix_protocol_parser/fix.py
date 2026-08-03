from __future__ import annotations

from dataclasses import dataclass

REQUIRED_ORDER_TAGS = {"35", "55", "54", "38", "44"}
SIDE_MAP = {"1": "buy", "2": "sell"}


@dataclass(frozen=True)
class OrderIntent:
    message_type: str
    symbol: str
    side: str
    quantity: int
    price: float


def parse_fix(message: str) -> dict[str, str]:
    if not isinstance(message, str):
        raise TypeError("legacy FIX input must be text")
    normalized = message.replace("|", "\x01")
    fields: dict[str, str] = {}
    for pair in normalized.strip("").split(""):
        if not pair:
            continue
        if "=" not in pair:
            raise ValueError(f"malformed FIX pair: {pair}")
        tag, value = pair.split("=", 1)
        fields[tag] = value
    return fields


def order_intent(message: str) -> OrderIntent:
    fields = parse_fix(message)
    missing = REQUIRED_ORDER_TAGS.difference(fields)
    if missing:
        raise ValueError(f"missing required tags: {sorted(missing)}")
    side = SIDE_MAP.get(fields["54"])
    if side is None:
        raise ValueError("unsupported side")
    quantity = int(fields["38"])
    price = float(fields["44"])
    if quantity <= 0 or price <= 0:
        raise ValueError("quantity and price must be positive")
    return OrderIntent(fields["35"], fields["55"], side, quantity, price)
