from __future__ import annotations

from collections.abc import Iterable

import pytest

SOH = b"\x01"


def build_fix(
    fields: Iterable[tuple[int | str, str | int]],
    *,
    begin_string: str = "FIX.4.4",
) -> bytes:
    body = b"".join(
        str(tag).encode("ascii") + b"=" + str(value).encode("ascii") + SOH for tag, value in fields
    )
    prefix = (
        b"8=" + begin_string.encode("ascii") + SOH + b"9=" + str(len(body)).encode("ascii") + SOH
    )
    checksum = sum(prefix + body) % 256
    return prefix + body + f"10={checksum:03d}".encode("ascii") + SOH


@pytest.fixture
def fix_builder():
    return build_fix


@pytest.fixture
def new_order_bytes(fix_builder):
    return fix_builder(
        [
            (35, "D"),
            (34, 7),
            (49, "CLIENT"),
            (56, "VENUE"),
            (52, "20260803-13:30:00.123456"),
            (11, "ORDER-7"),
            (55, "NVDA"),
            (54, 1),
            (38, 100),
            (40, 2),
            (44, "125.50000000"),
            (59, 0),
            (60, "20260803-13:30:00.123456"),
        ]
    )
