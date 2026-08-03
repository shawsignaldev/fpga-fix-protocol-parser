from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any


class FailureCode(str, Enum):
    MALFORMED_FIELD = "malformed_field"
    FIELD_ORDER = "field_order"
    MISSING_TRAILER = "missing_trailer"
    INVALID_CHECKSUM_FORMAT = "invalid_checksum_format"
    CHECKSUM_MISMATCH = "checksum_mismatch"
    INVALID_BODY_LENGTH = "invalid_body_length"
    BODY_LENGTH_MISMATCH = "body_length_mismatch"
    UNSUPPORTED_VERSION = "unsupported_version"
    INVALID_TAG = "invalid_tag"
    EMPTY_VALUE = "empty_value"
    INVALID_ASCII = "invalid_ascii"
    DUPLICATE_TAG = "duplicate_tag"
    UNKNOWN_TAG = "unknown_tag"
    MESSAGE_TOO_LARGE = "message_too_large"
    TOO_MANY_FIELDS = "too_many_fields"
    TAG_TOO_LONG = "tag_too_long"
    VALUE_TOO_LONG = "value_too_long"
    MISSING_REQUIRED_TAG = "missing_required_tag"
    UNSUPPORTED_MESSAGE_TYPE = "unsupported_message_type"
    INVALID_INTEGER = "invalid_integer"
    INVALID_PRICE = "invalid_price"
    NUMERIC_OVERFLOW = "numeric_overflow"
    INVALID_TIMESTAMP = "invalid_timestamp"
    INVALID_VALUE = "invalid_value"
    STREAM_DESYNCHRONIZED = "stream_desynchronized"
    STREAM_BUFFER_OVERFLOW = "stream_buffer_overflow"
    INPUT_TOO_LARGE = "input_too_large"
    PATH_COLLISION = "path_collision"
    IO_FAILURE = "io_failure"


@dataclass(frozen=True, slots=True)
class FailureTelemetry:
    code: FailureCode
    message: str
    tag: int | None = None
    offset: int | None = None
    expected: str | None = None
    actual: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["code"] = self.code.value
        return {key: value for key, value in payload.items() if value is not None}


class FixProtocolError(ValueError):
    def __init__(
        self,
        code: FailureCode,
        message: str,
        *,
        tag: int | None = None,
        offset: int | None = None,
        expected: str | None = None,
        actual: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.telemetry = FailureTelemetry(code, message, tag, offset, expected, actual)
