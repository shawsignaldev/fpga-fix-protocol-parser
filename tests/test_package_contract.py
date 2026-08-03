from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_package_uses_a_license_expression_without_a_legacy_license_classifier():
    metadata = (ROOT / "pyproject.toml").read_text(encoding="utf-8")

    assert 'license = "MIT"' in metadata
    assert "License :: OSI Approved :: MIT License" not in metadata


def test_runtime_source_avoids_datetime_utc_added_after_python_310():
    codec = (ROOT / "src" / "fpga_fix_protocol_parser" / "codec.py").read_text(encoding="utf-8")

    assert "from datetime import UTC" not in codec
