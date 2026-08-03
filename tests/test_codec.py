from __future__ import annotations

from dataclasses import replace

import pytest

from fpga_fix_protocol_parser import (
    DuplicatePolicy,
    FailureCode,
    FixProtocolError,
    ParserConfig,
    UnknownTagPolicy,
    parse_message,
)


def test_parses_byte_accurate_fix_message(new_order_bytes):
    message = parse_message(new_order_bytes)

    assert message.begin_string == "FIX.4.4"
    assert message.body_length > 0
    assert message.msg_type == "D"
    assert message[55] == "NVDA"
    assert message.checksum == sum(new_order_bytes[:-7]) % 256
    assert message.raw == new_order_bytes


@pytest.mark.parametrize(
    "version", ["FIX.4.0", "FIX.4.1", "FIX.4.2", "FIX.4.3", "FIX.4.4", "FIXT.1.1"]
)
def test_accepts_supported_begin_strings(fix_builder, version):
    raw = fix_builder([(35, "0"), (34, 1)], begin_string=version)
    assert parse_message(raw).begin_string == version


@pytest.mark.parametrize("version", ["FIX.3.0", "FIX.5.0", "fix.4.4", "FIX44", "FIX.4.4 "])
def test_rejects_unsupported_begin_strings(fix_builder, version):
    raw = fix_builder([(35, "0")], begin_string=version)
    with pytest.raises(FixProtocolError) as caught:
        parse_message(raw)
    assert caught.value.code is FailureCode.UNSUPPORTED_VERSION


@pytest.mark.parametrize("replacement", [b"|", b"\n", b"\r", b"\x00"])
def test_requires_soh_field_framing(new_order_bytes, replacement):
    raw = new_order_bytes.replace(b"\x01", replacement)
    with pytest.raises(FixProtocolError) as caught:
        parse_message(raw)
    assert caught.value.code in {FailureCode.MALFORMED_FIELD, FailureCode.MISSING_TRAILER}


def test_begin_string_must_be_first(new_order_bytes):
    raw = b"35=D\x01" + new_order_bytes
    with pytest.raises(FixProtocolError) as caught:
        parse_message(raw)
    assert caught.value.code is FailureCode.FIELD_ORDER


def test_body_length_must_be_second(new_order_bytes):
    first_end = new_order_bytes.index(b"\x01") + 1
    raw = new_order_bytes[:first_end] + b"35=D\x01" + new_order_bytes[first_end:]
    with pytest.raises(FixProtocolError) as caught:
        parse_message(raw)
    assert caught.value.code is FailureCode.FIELD_ORDER


def test_message_type_must_be_first_body_field(fix_builder):
    raw = fix_builder([(34, 1), (35, "D"), (11, "A")])
    with pytest.raises(FixProtocolError) as caught:
        parse_message(raw)
    assert caught.value.code is FailureCode.FIELD_ORDER


def test_checksum_must_be_last(new_order_bytes):
    raw = new_order_bytes + b"55=SPY\x01"
    with pytest.raises(FixProtocolError) as caught:
        parse_message(raw)
    assert caught.value.code is FailureCode.MISSING_TRAILER


@pytest.mark.parametrize("checksum", [b"10=00\x01", b"10=0000\x01", b"10=ABC\x01", b"10=-01\x01"])
def test_checksum_is_exactly_three_ascii_digits(new_order_bytes, checksum):
    raw = new_order_bytes[:-7] + checksum
    with pytest.raises(FixProtocolError) as caught:
        parse_message(raw)
    assert caught.value.code is FailureCode.INVALID_CHECKSUM_FORMAT


def test_rejects_checksum_mismatch(new_order_bytes):
    wrong = (int(new_order_bytes[-4:-1]) + 1) % 256
    raw = new_order_bytes[:-7] + f"10={wrong:03d}".encode() + b"\x01"
    with pytest.raises(FixProtocolError) as caught:
        parse_message(raw)
    assert caught.value.code is FailureCode.CHECKSUM_MISMATCH
    assert caught.value.telemetry.expected == str(sum(raw[:-7]) % 256)


@pytest.mark.parametrize("delta", [-10, -1, 1, 10, 100])
def test_rejects_body_length_mismatch(new_order_bytes, delta):
    start = new_order_bytes.index(b"9=") + 2
    end = new_order_bytes.index(b"\x01", start)
    stated = int(new_order_bytes[start:end]) + delta
    raw = new_order_bytes[:start] + str(stated).encode() + new_order_bytes[end:]
    with pytest.raises(FixProtocolError) as caught:
        parse_message(raw)
    assert caught.value.code is FailureCode.BODY_LENGTH_MISMATCH


@pytest.mark.parametrize("raw_field", [b"A=1", b"=1", b"1", b"1=", b"01=1", b"+1=1", b" 1=1"])
def test_rejects_malformed_fields(fix_builder, raw_field):
    valid = fix_builder([(35, "0")])
    body_start = valid.index(b"\x01", valid.index(b"9=")) + 1
    body = raw_field + b"\x01" + valid[body_start:-7]
    prefix = valid[: valid.index(b"9=") + 2] + str(len(body)).encode() + b"\x01"
    rebuilt = prefix + body
    raw = rebuilt + f"10={sum(rebuilt) % 256:03d}".encode() + b"\x01"
    with pytest.raises(FixProtocolError) as caught:
        parse_message(raw)
    assert caught.value.code in {
        FailureCode.INVALID_TAG,
        FailureCode.MALFORMED_FIELD,
        FailureCode.EMPTY_VALUE,
    }


@pytest.mark.parametrize("byte", [0, 9, 10, 13, 31, 127, 128, 255])
def test_rejects_non_printing_or_non_ascii_values(fix_builder, byte):
    raw = fix_builder([(35, "0"), (58, "SAFE")])
    raw = raw.replace(b"SAFE", bytes([byte]))
    prefix = raw[:-7]
    raw = prefix + f"10={sum(prefix) % 256:03d}".encode() + b"\x01"
    with pytest.raises(FixProtocolError) as caught:
        parse_message(raw)
    assert caught.value.code is FailureCode.INVALID_ASCII


def test_duplicate_policy_rejects_by_default(fix_builder):
    raw = fix_builder([(35, "0"), (58, "one"), (58, "two")])
    with pytest.raises(FixProtocolError) as caught:
        parse_message(raw)
    assert caught.value.code is FailureCode.DUPLICATE_TAG
    assert caught.value.telemetry.tag == 58


@pytest.mark.parametrize("policy", list(DuplicatePolicy))
@pytest.mark.parametrize(
    ("tag", "value"),
    [(8, "FIX.4.4"), (9, "1"), (35, "0"), (10, "000")],
)
def test_structural_tags_are_unique_under_every_duplicate_policy(fix_builder, policy, tag, value):
    config = replace(ParserConfig(), duplicate_policy=policy)
    raw = fix_builder([(35, "0"), (tag, value)])

    with pytest.raises(FixProtocolError) as caught:
        parse_message(raw, config)

    assert caught.value.code is FailureCode.DUPLICATE_TAG
    assert caught.value.telemetry.tag == tag


def test_duplicate_policy_can_keep_first(fix_builder):
    config = replace(ParserConfig(), duplicate_policy=DuplicatePolicy.KEEP_FIRST)
    message = parse_message(fix_builder([(35, "0"), (58, "one"), (58, "two")]), config)
    assert message[58] == "one"
    assert message.get_all(58) == ("one", "two")


def test_duplicate_policy_can_keep_last(fix_builder):
    config = replace(ParserConfig(), duplicate_policy=DuplicatePolicy.KEEP_LAST)
    message = parse_message(fix_builder([(35, "0"), (58, "one"), (58, "two")]), config)
    assert message[58] == "two"


def test_duplicate_policy_allows_identical_only(fix_builder):
    config = replace(ParserConfig(), duplicate_policy=DuplicatePolicy.ALLOW_IDENTICAL)
    message = parse_message(fix_builder([(35, "0"), (58, "same"), (58, "same")]), config)
    assert message[58] == "same"
    with pytest.raises(FixProtocolError):
        parse_message(fix_builder([(35, "0"), (58, "same"), (58, "different")]), config)


def test_unknown_tag_policy_can_reject(fix_builder):
    config = replace(ParserConfig(), unknown_tag_policy=UnknownTagPolicy.REJECT)
    with pytest.raises(FixProtocolError) as caught:
        parse_message(fix_builder([(35, "0"), (9999, "private")]), config)
    assert caught.value.code is FailureCode.UNKNOWN_TAG


def test_unknown_tag_policy_allows_and_retains_by_default(fix_builder):
    message = parse_message(fix_builder([(35, "0"), (9999, "private")]))
    assert message[9999] == "private"


@pytest.mark.parametrize(
    ("attribute", "value", "code"),
    [
        ("max_message_bytes", 31, FailureCode.MESSAGE_TOO_LARGE),
        ("max_fields", 3, FailureCode.TOO_MANY_FIELDS),
        ("max_tag_digits", 1, FailureCode.TAG_TOO_LONG),
        ("max_value_bytes", 2, FailureCode.VALUE_TOO_LONG),
    ],
)
def test_parser_enforces_configured_resource_bounds(new_order_bytes, attribute, value, code):
    config = replace(ParserConfig(), **{attribute: value})
    with pytest.raises(FixProtocolError) as caught:
        parse_message(new_order_bytes, config)
    assert caught.value.code is code


def test_parser_rejects_text_to_keep_wire_semantics_explicit():
    with pytest.raises(TypeError, match="bytes-like"):
        parse_message("8=FIX.4.4\x019=0\x01")


def test_message_is_immutable(new_order_bytes):
    message = parse_message(new_order_bytes)
    with pytest.raises((AttributeError, TypeError)):
        message.fields[0] = message.fields[0]
