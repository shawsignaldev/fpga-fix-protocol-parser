from __future__ import annotations

from dataclasses import dataclass

from .codec import ParserConfig, parse_message
from .errors import FailureCode, FailureTelemetry, FixProtocolError
from .model import FixMessage


@dataclass(frozen=True, slots=True)
class StreamResult:
    messages: tuple[FixMessage, ...]
    failures: tuple[FailureTelemetry, ...]


class FixStreamDecoder:
    def __init__(
        self,
        config: ParserConfig | None = None,
        *,
        max_buffer_bytes: int | None = None,
    ) -> None:
        self.config = config or ParserConfig()
        self.max_buffer_bytes = max_buffer_bytes or self.config.max_message_bytes * 2
        if self.max_buffer_bytes <= 0:
            raise ValueError("max_buffer_bytes must be positive")
        self._buffer = bytearray()

    @property
    def buffered_bytes(self) -> int:
        return len(self._buffer)

    def _failure(
        self, code: FailureCode, message: str, *, actual: str | None = None
    ) -> FailureTelemetry:
        return FailureTelemetry(code, message, actual=actual)

    def feed(self, chunk: bytes | bytearray | memoryview) -> StreamResult:
        if not isinstance(chunk, (bytes, bytearray, memoryview)):
            raise TypeError("stream chunk must be bytes-like")
        self._buffer.extend(chunk)
        messages: list[FixMessage] = []
        failures: list[FailureTelemetry] = []
        while self._buffer:
            if not self._buffer.startswith(b"8=FIX"):
                marker = self._buffer.find(b"8=FIX", 1)
                if marker < 0:
                    keep = min(len(self._buffer), 4)
                    dropped = len(self._buffer) - keep
                    if dropped:
                        del self._buffer[:dropped]
                        failures.append(
                            self._failure(
                                FailureCode.STREAM_DESYNCHRONIZED,
                                "discarded bytes before frame",
                                actual=str(dropped),
                            )
                        )
                    break
                del self._buffer[:marker]
                failures.append(
                    self._failure(
                        FailureCode.STREAM_DESYNCHRONIZED,
                        "discarded bytes before frame",
                        actual=str(marker),
                    )
                )
            first_end = self._buffer.find(SOH_BYTES)
            if first_end < 0:
                break
            second_start = first_end + 1
            second_end = self._buffer.find(SOH_BYTES, second_start)
            if second_end < 0:
                break
            length_field = bytes(self._buffer[second_start:second_end])
            if not length_field.startswith(b"9="):
                failures.append(self._failure(FailureCode.FIELD_ORDER, "BodyLength must be second"))
                del self._buffer[: second_end + 1]
                continue
            length_text = length_field[2:]
            if not length_text.isdigit() or (len(length_text) > 1 and length_text.startswith(b"0")):
                failures.append(
                    self._failure(FailureCode.INVALID_BODY_LENGTH, "invalid BodyLength framing")
                )
                del self._buffer[: second_end + 1]
                continue
            body_length = int(length_text)
            total_length = second_end + 1 + body_length + 7
            if total_length > self.config.max_message_bytes:
                failures.append(
                    self._failure(
                        FailureCode.MESSAGE_TOO_LARGE,
                        "framed message exceeds configured bound",
                        actual=str(total_length),
                    )
                )
                del self._buffer[: second_end + 1]
                continue
            if len(self._buffer) < total_length:
                break
            frame = bytes(self._buffer[:total_length])
            del self._buffer[:total_length]
            try:
                messages.append(parse_message(frame, self.config))
            except FixProtocolError as error:
                failures.append(error.telemetry)
        if len(self._buffer) > self.max_buffer_bytes:
            discarded = len(self._buffer) - self.max_buffer_bytes
            del self._buffer[:discarded]
            failures.append(
                self._failure(
                    FailureCode.STREAM_BUFFER_OVERFLOW,
                    "stream buffer bound exceeded",
                    actual=str(discarded),
                )
            )
        return StreamResult(tuple(messages), tuple(failures))


SOH_BYTES = b"\x01"
