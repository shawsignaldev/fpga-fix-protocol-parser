from __future__ import annotations

from dataclasses import asdict, is_dataclass
from datetime import datetime
from enum import Enum
from typing import Any

from .model import FixedPrice, FixMessage


def to_jsonable(value: Any) -> Any:
    if isinstance(value, FixMessage):
        return {
            "begin_string": value.begin_string,
            "body_length": value.body_length,
            "msg_type": value.msg_type,
            "checksum": value.checksum,
            "fields": [
                {"tag": field.tag, "value": field.value, "offset": field.offset}
                for field in value.fields
            ],
        }
    if isinstance(value, FixedPrice):
        return {"wire": value.to_wire(), "atoms": value.atoms, "scale_digits": 8}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat().replace("+00:00", "Z")
    if is_dataclass(value):
        return {key: to_jsonable(item) for key, item in asdict(value).items()}
    if isinstance(value, dict):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [to_jsonable(item) for item in value]
    return value
