from __future__ import annotations

import json
import re
from pathlib import Path

from fpga_fix_protocol_parser.codec import decode_intent, parse_message
from fpga_fix_protocol_parser.vectors import build_rtl_vectors, write_rtl_vectors


def test_rtl_vectors_cover_success_and_failure_statuses():
    vectors = build_rtl_vectors()
    names = {vector.name for vector in vectors}
    assert {
        "limit_buy",
        "market_sell",
        "bad_checksum",
        "unsupported_type",
        "price_overflow",
        "noncanonical_tag",
        "noncanonical_quantity",
        "price_48bit_max",
        "price_48bit_overflow",
    } <= names
    assert any(vector.expected.valid for vector in vectors)
    assert any(not vector.expected.valid for vector in vectors)


def test_positive_rtl_vectors_are_valid_python_order_intents():
    for vector in build_rtl_vectors():
        if vector.expected.valid:
            assert decode_intent(parse_message(vector.wire)).symbol == vector.expected.symbol


def test_vector_generation_is_deterministic(tmp_path):
    write_rtl_vectors(tmp_path)
    first = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    write_rtl_vectors(tmp_path)
    second = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    assert first == second
    manifest = json.loads(first["manifest.json"])
    assert manifest["schema_version"] == 1


def test_hex_files_are_one_byte_per_line(tmp_path):
    write_rtl_vectors(tmp_path)
    for path in tmp_path.glob("*.hex"):
        lines = path.read_text().splitlines()
        assert lines
        assert all(len(line) == 2 and int(line, 16) >= 0 for line in lines)


def test_testbench_lengths_match_generated_vectors():
    testbench = (Path(__file__).parents[1] / "rtl" / "tb_fix_order_entry_parser.sv").read_text(
        encoding="utf-8"
    )
    configured = {
        name: int(length)
        for name, length in re.findall(
            r'send_vector\("vectors/([^".]+)\.hex",\s*(\d+)\)', testbench
        )
    }

    assert configured == {vector.name: len(vector.wire) for vector in build_rtl_vectors()}
