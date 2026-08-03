from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from .codec import decode_intent, parse_message
from .errors import FailureCode, FailureTelemetry, FixProtocolError
from .reporting import ReportPublicationError, write_report_pair
from .serialization import to_jsonable
from .vectors import write_rtl_vectors

MAX_CLI_INPUT_BYTES = 1024 * 1024


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fix-parser", description="Bounded FIX 4.x parser and RTL-vector tool"
    )
    parser.set_defaults(command=None)
    subparsers = parser.add_subparsers(dest="command")
    for name in ("parse", "validate"):
        command = subparsers.add_parser(name, allow_abbrev=False)
        command.add_argument("--input", required=True, type=Path)
    vector = subparsers.add_parser("vector", allow_abbrev=False)
    vector.add_argument("--output", required=False, type=Path, default=Path("vectors"))
    report = subparsers.add_parser("report", allow_abbrev=False)
    report.add_argument("--input", required=True, type=Path)
    report.add_argument("--output", required=True, type=Path)
    return parser


def _emit(payload: dict, *, error: bool = False) -> None:
    stream = sys.stderr if error else sys.stdout
    stream.write(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
    )


def _read_bounded(path: Path) -> bytes:
    size = path.stat().st_size
    if size > MAX_CLI_INPUT_BYTES:
        raise FixProtocolError(
            FailureCode.INPUT_TOO_LARGE,
            "input exceeds CLI byte bound",
            expected=str(MAX_CLI_INPUT_BYTES),
            actual=str(size),
        )
    with path.open("rb") as handle:
        data = handle.read(MAX_CLI_INPUT_BYTES + 1)
    if len(data) > MAX_CLI_INPUT_BYTES:
        raise FixProtocolError(FailureCode.INPUT_TOO_LARGE, "input exceeds CLI byte bound")
    return data


def _parse_payload(path: Path) -> dict:
    message = parse_message(_read_bounded(path))
    intent = None
    if message.msg_type in {"D", "F", "G"}:
        intent = decode_intent(message)
    return {"ok": True, "message": to_jsonable(message), "intent": to_jsonable(intent)}


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    arguments = parser.parse_args(argv)
    if arguments.command is None:
        parser.print_help()
        return 0
    try:
        if arguments.command == "vector":
            paths = write_rtl_vectors(arguments.output)
            _emit({"ok": True, "files": [str(path) for path in paths]})
            return 0
        if arguments.command == "report":
            input_resolved = arguments.input.resolve(strict=False)
            outputs = (
                arguments.output.with_suffix(".json").resolve(strict=False),
                arguments.output.with_suffix(".md").resolve(strict=False),
            )
            if input_resolved in outputs:
                raise FixProtocolError(
                    FailureCode.PATH_COLLISION, "input path collides with a report output"
                )
            payload = _parse_payload(arguments.input)
            payload["summary"] = (
                f"Validated FIX {payload['message']['begin_string']} message type {payload['message']['msg_type']}."
            )
            payload["messages"] = [payload["message"]]
            paths = write_report_pair(arguments.output, payload)
            _emit({"ok": True, "files": [str(path) for path in paths]})
            return 0
        payload = _parse_payload(arguments.input)
        if arguments.command == "validate":
            payload = {"ok": True, "msg_type": payload["message"]["msg_type"]}
        _emit(payload)
        return 0
    except FixProtocolError as error:
        _emit({"ok": False, "failure": error.telemetry.to_dict()}, error=True)
        return 2
    except (OSError, ReportPublicationError) as error:
        telemetry = FailureTelemetry(FailureCode.IO_FAILURE, str(error))
        _emit({"ok": False, "failure": telemetry.to_dict()}, error=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
