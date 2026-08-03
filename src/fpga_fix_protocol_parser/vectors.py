from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

SOH = b"\x01"


@dataclass(frozen=True, slots=True)
class RtlExpected:
    valid: bool
    status: int
    side: int = 0
    quantity: int = 0
    price_atoms: int = 0
    symbol: str = ""


@dataclass(frozen=True, slots=True)
class RtlVector:
    name: str
    wire: bytes
    expected: RtlExpected


def _frame(fields: list[tuple[int | str, str]]) -> bytes:
    body = b"".join(f"{tag}={value}".encode("ascii") + SOH for tag, value in fields)
    prefix = b"8=FIX.4.4\x019=" + str(len(body)).encode("ascii") + SOH
    before_checksum = prefix + body
    return before_checksum + f"10={sum(before_checksum) % 256:03d}".encode("ascii") + SOH


def build_rtl_vectors() -> tuple[RtlVector, ...]:
    limit = _frame(
        [
            (35, "D"),
            (11, "A1"),
            (55, "NVDA"),
            (54, "1"),
            (38, "100"),
            (40, "2"),
            (44, "125.5000"),
            (60, "20260803-14:30:00"),
        ]
    )
    market = _frame(
        [
            (35, "D"),
            (11, "A2"),
            (55, "MU"),
            (54, "2"),
            (38, "50"),
            (40, "1"),
            (60, "20260803-14:30:00"),
        ]
    )
    bad_checksum = limit[:-4] + b"000\x01"
    unsupported = _frame([(35, "F"), (11, "A3"), (55, "NVDA"), (54, "1"), (38, "1"), (40, "1")])
    overflow = _frame(
        [(35, "D"), (11, "A4"), (55, "NVDA"), (54, "1"), (38, "1"), (40, "2"), (44, "999999999999")]
    )
    noncanonical_tag = _frame(
        [(35, "D"), ("011", "A5"), (55, "NVDA"), (54, "1"), (38, "1"), (40, "1")]
    )
    noncanonical_quantity = _frame(
        [(35, "D"), (11, "A6"), (55, "NVDA"), (54, "1"), (38, "001"), (40, "1")]
    )
    price_48bit_max = _frame(
        [
            (35, "D"),
            (11, "A7"),
            (55, "NVDA"),
            (54, "1"),
            (38, "1"),
            (40, "2"),
            (44, "28147497671.0655"),
            (60, "20260803-14:30:00"),
        ]
    )
    price_48bit_overflow = _frame(
        [
            (35, "D"),
            (11, "A8"),
            (55, "NVDA"),
            (54, "1"),
            (38, "1"),
            (40, "2"),
            (44, "28147497671.9999"),
        ]
    )
    return (
        RtlVector("limit_buy", limit, RtlExpected(True, 0, 1, 100, 1_255_000, "NVDA")),
        RtlVector("market_sell", market, RtlExpected(True, 0, 2, 50, 0, "MU")),
        RtlVector("bad_checksum", bad_checksum, RtlExpected(False, 4)),
        RtlVector("unsupported_type", unsupported, RtlExpected(False, 6)),
        RtlVector("price_overflow", overflow, RtlExpected(False, 8)),
        RtlVector("noncanonical_tag", noncanonical_tag, RtlExpected(False, 1)),
        RtlVector("noncanonical_quantity", noncanonical_quantity, RtlExpected(False, 7)),
        RtlVector(
            "price_48bit_max",
            price_48bit_max,
            RtlExpected(True, 0, 1, 1, 281_474_976_710_655, "NVDA"),
        ),
        RtlVector("price_48bit_overflow", price_48bit_overflow, RtlExpected(False, 8)),
    )


def write_rtl_vectors(directory: str | Path) -> tuple[Path, ...]:
    target = Path(directory)
    target.mkdir(parents=True, exist_ok=True)
    vectors = build_rtl_vectors()
    written: list[Path] = []
    manifest_vectors = []
    for vector in vectors:
        path = target / f"{vector.name}.hex"
        path.write_text(
            "".join(f"{byte:02x}\n" for byte in vector.wire), encoding="ascii", newline="\n"
        )
        written.append(path)
        manifest_vectors.append(
            {
                "name": vector.name,
                "file": path.name,
                "length": len(vector.wire),
                "expected": {
                    "valid": vector.expected.valid,
                    "status": vector.expected.status,
                    "side": vector.expected.side,
                    "quantity": vector.expected.quantity,
                    "price_atoms": vector.expected.price_atoms,
                    "symbol": vector.expected.symbol,
                },
            }
        )
    manifest = target / "manifest.json"
    manifest.write_text(
        json.dumps({"schema_version": 1, "vectors": manifest_vectors}, sort_keys=True, indent=2)
        + "\n",
        encoding="ascii",
        newline="\n",
    )
    written.append(manifest)
    return tuple(written)
