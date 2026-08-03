from __future__ import annotations

import itertools

import pytest

from fpga_fix_protocol_parser import (
    FailureCode,
    FixStreamDecoder,
    SessionConfig,
    SessionEvent,
    SessionValidator,
    parse_message,
)


@pytest.mark.parametrize("chunk_size", [1, 2, 3, 5, 7, 16, 31, 64, 4096])
def test_stream_decoder_handles_every_fragment_size(new_order_bytes, chunk_size):
    decoder = FixStreamDecoder()
    messages = []
    failures = []
    for start in range(0, len(new_order_bytes), chunk_size):
        result = decoder.feed(new_order_bytes[start : start + chunk_size])
        messages.extend(result.messages)
        failures.extend(result.failures)
    assert [message.msg_type for message in messages] == ["D"]
    assert failures == []
    assert decoder.buffered_bytes == 0


def test_stream_decoder_extracts_multiple_messages(fix_builder):
    first = fix_builder([(35, "0"), (34, 1)])
    second = fix_builder([(35, "0"), (34, 2)])
    result = FixStreamDecoder().feed(first + second)
    assert [message[34] for message in result.messages] == ["1", "2"]


def test_stream_decoder_retains_partial_tail(fix_builder):
    first = fix_builder([(35, "0"), (34, 1)])
    second = fix_builder([(35, "0"), (34, 2)])
    decoder = FixStreamDecoder()
    result = decoder.feed(first + second[:10])
    assert len(result.messages) == 1
    assert decoder.buffered_bytes == 10
    result = decoder.feed(second[10:])
    assert result.messages[0][34] == "2"


def test_stream_decoder_reports_and_resynchronizes_after_noise(fix_builder):
    valid = fix_builder([(35, "0"), (34, 1)])
    result = FixStreamDecoder().feed(b"noise\x01bad" + valid)
    assert result.failures[0].code is FailureCode.STREAM_DESYNCHRONIZED
    assert len(result.messages) == 1


def test_stream_decoder_reports_bad_complete_frame_then_continues(fix_builder):
    bad = bytearray(fix_builder([(35, "0"), (34, 1)]))
    bad[-4] = ord("9") if bad[-4] != ord("9") else ord("8")
    good = fix_builder([(35, "0"), (34, 2)])
    result = FixStreamDecoder().feed(bytes(bad) + good)
    assert result.failures[0].code is FailureCode.CHECKSUM_MISMATCH
    assert result.messages[0][34] == "2"


def test_stream_decoder_enforces_buffer_bound():
    decoder = FixStreamDecoder(max_buffer_bytes=64)
    result = decoder.feed(b"8=FIX.4.4\x019=999999\x01" + b"A" * 100)
    assert any(
        failure.code in {FailureCode.MESSAGE_TOO_LARGE, FailureCode.STREAM_BUFFER_OVERFLOW}
        for failure in result.failures
    )
    assert decoder.buffered_bytes <= 64


def test_stream_decoder_rejects_text_chunks():
    with pytest.raises(TypeError, match="bytes-like"):
        FixStreamDecoder().feed("text")


def test_session_accepts_expected_sequence_and_advances(fix_builder):
    validator = SessionValidator(
        SessionConfig(sender_comp_id="CLIENT", target_comp_id="VENUE", expected_sequence=7)
    )
    message = parse_message(fix_builder([(35, "0"), (34, 7), (49, "CLIENT"), (56, "VENUE")]))
    decision = validator.validate(message)
    assert decision.accepted
    assert decision.events == (SessionEvent.ACCEPTED,)
    assert decision.expected_before == 7
    assert decision.expected_after == 8


@pytest.mark.parametrize(
    ("sequence", "event"),
    [
        (6, SessionEvent.SEQUENCE_TOO_LOW),
        (8, SessionEvent.SEQUENCE_GAP),
        (100, SessionEvent.SEQUENCE_GAP),
    ],
)
def test_session_rejects_out_of_sequence_without_advancing(fix_builder, sequence, event):
    validator = SessionValidator(SessionConfig(expected_sequence=7))
    message = parse_message(fix_builder([(35, "0"), (34, sequence)]))
    decision = validator.validate(message)
    assert not decision.accepted
    assert event in decision.events
    assert validator.expected_sequence == 7


@pytest.mark.parametrize(
    ("tag", "value", "event"),
    [(49, "WRONG", SessionEvent.SENDER_MISMATCH), (56, "WRONG", SessionEvent.TARGET_MISMATCH)],
)
def test_session_validates_comp_ids(fix_builder, tag, value, event):
    fields = [(35, "0"), (34, 1), (49, "CLIENT"), (56, "VENUE")]
    fields = [
        (field_tag, value if field_tag == tag else field_value) for field_tag, field_value in fields
    ]
    validator = SessionValidator(SessionConfig(sender_comp_id="CLIENT", target_comp_id="VENUE"))
    decision = validator.validate(parse_message(fix_builder(fields)))
    assert not decision.accepted
    assert event in decision.events


def test_session_reports_missing_sequence(fix_builder):
    decision = SessionValidator().validate(parse_message(fix_builder([(35, "0")])))
    assert not decision.accepted
    assert decision.events == (SessionEvent.MISSING_SEQUENCE,)


@pytest.mark.parametrize("sequence", ["0", "-1", "+1", "01", "1.0", "999999999999"])
def test_session_rejects_invalid_sequence_numbers(fix_builder, sequence):
    decision = SessionValidator().validate(parse_message(fix_builder([(35, "0"), (34, sequence)])))
    assert not decision.accepted
    assert SessionEvent.INVALID_SEQUENCE in decision.events


def test_session_reset_is_explicit():
    validator = SessionValidator(SessionConfig(expected_sequence=4))
    validator.reset(20)
    assert validator.expected_sequence == 20
    with pytest.raises(ValueError):
        validator.reset(0)


def test_fragmentation_is_invariant_across_all_two_part_splits(new_order_bytes):
    for split in range(len(new_order_bytes) + 1):
        decoder = FixStreamDecoder()
        results = [decoder.feed(new_order_bytes[:split]), decoder.feed(new_order_bytes[split:])]
        messages = list(itertools.chain.from_iterable(result.messages for result in results))
        assert len(messages) == 1
        assert messages[0].raw == new_order_bytes
