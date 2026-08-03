from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .model import FixMessage


class SessionEvent(str, Enum):
    ACCEPTED = "accepted"
    MISSING_SEQUENCE = "missing_sequence"
    INVALID_SEQUENCE = "invalid_sequence"
    SEQUENCE_TOO_LOW = "sequence_too_low"
    SEQUENCE_GAP = "sequence_gap"
    SENDER_MISMATCH = "sender_mismatch"
    TARGET_MISMATCH = "target_mismatch"


@dataclass(frozen=True, slots=True)
class SessionConfig:
    sender_comp_id: str | None = None
    target_comp_id: str | None = None
    expected_sequence: int = 1
    max_sequence: int = (1 << 31) - 1

    def __post_init__(self) -> None:
        if not 1 <= self.expected_sequence <= self.max_sequence:
            raise ValueError("expected_sequence is outside the supported range")


@dataclass(frozen=True, slots=True)
class SessionDecision:
    accepted: bool
    expected_before: int
    expected_after: int
    received: int | None
    events: tuple[SessionEvent, ...]


class SessionValidator:
    def __init__(self, config: SessionConfig | None = None) -> None:
        self.config = config or SessionConfig()
        self.expected_sequence = self.config.expected_sequence

    def reset(self, expected_sequence: int = 1) -> None:
        if not 1 <= expected_sequence <= self.config.max_sequence:
            raise ValueError("expected_sequence is outside the supported range")
        self.expected_sequence = expected_sequence

    def validate(self, message: FixMessage) -> SessionDecision:
        before = self.expected_sequence
        sequence_text = message.get(34)
        if sequence_text is None:
            return SessionDecision(False, before, before, None, (SessionEvent.MISSING_SEQUENCE,))
        if (
            not sequence_text.isascii()
            or not sequence_text.isdigit()
            or (len(sequence_text) > 1 and sequence_text[0] == "0")
        ):
            return SessionDecision(False, before, before, None, (SessionEvent.INVALID_SEQUENCE,))
        sequence = int(sequence_text)
        if not 1 <= sequence <= self.config.max_sequence:
            return SessionDecision(
                False, before, before, sequence, (SessionEvent.INVALID_SEQUENCE,)
            )
        events: list[SessionEvent] = []
        if self.config.sender_comp_id is not None and message.get(49) != self.config.sender_comp_id:
            events.append(SessionEvent.SENDER_MISMATCH)
        if self.config.target_comp_id is not None and message.get(56) != self.config.target_comp_id:
            events.append(SessionEvent.TARGET_MISMATCH)
        if sequence < before:
            events.append(SessionEvent.SEQUENCE_TOO_LOW)
        elif sequence > before:
            events.append(SessionEvent.SEQUENCE_GAP)
        if events:
            return SessionDecision(False, before, before, sequence, tuple(events))
        self.expected_sequence += 1
        return SessionDecision(
            True, before, self.expected_sequence, sequence, (SessionEvent.ACCEPTED,)
        )
