from __future__ import annotations

import html
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any

_SAFE_NAME = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z", re.ASCII)
_WINDOWS_RESERVED = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{number}" for number in range(1, 10)),
    *(f"LPT{number}" for number in range(1, 10)),
}


class ReportPublicationError(OSError):
    """A report pair could not be published as one logical transaction."""


def _markdown_text(value: Any) -> str:
    text = str(value).replace("javascript:", "blocked:").replace("JAVASCRIPT:", "blocked:")
    text = html.escape(text, quote=True)
    return (
        text.replace("\\", "\\\\")
        .replace("|", "\\|")
        .replace("[", "\\[")
        .replace("]", "\\]")
        .replace("(", "\\(")
        .replace(")", "\\)")
        .replace("\r\n", " ")
        .replace("\r", " ")
        .replace("\n", " ")
    )


def render_markdown(payload: dict[str, Any]) -> str:
    lines = ["# FIX Protocol Report", "", "## Summary", ""]
    summary = payload.get("summary", "No summary was provided.")
    lines.append(_markdown_text(summary))
    lines.extend(["", "## Results", "", "| Field | Value |", "| --- | --- |"])
    for key in sorted(payload):
        if key in {"summary", "messages"}:
            continue
        value = payload[key]
        rendered = (
            json.dumps(value, sort_keys=True, separators=(",", ":"))
            if isinstance(value, (dict, list))
            else value
        )
        lines.append(f"| {_markdown_text(key)} | {_markdown_text(rendered)} |")
    messages = payload.get("messages", [])
    if isinstance(messages, list) and messages:
        lines.extend(["", "## Messages", ""])
        for index, message in enumerate(messages, start=1):
            lines.append(f"### Message {index}")
            lines.append("")
            if isinstance(message, dict):
                for key in sorted(message):
                    lines.append(f"- **{_markdown_text(key)}:** {_markdown_text(message[key])}")
            else:
                lines.append(_markdown_text(message))
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _validate_base(base: Path) -> None:
    name = base.name
    if ".." in base.parts or (base.exists() and base.is_dir()):
        raise ValueError("report base must identify a file within its stated parent")
    if _SAFE_NAME.fullmatch(name) is None or name.split(".", 1)[0].upper() in _WINDOWS_RESERVED:
        raise ValueError("report base name must be a conservative portable file name")
    if not base.parent.exists() or not base.parent.is_dir():
        raise OSError("report parent directory must already exist")


def _write_new(path: Path, data: bytes) -> None:
    with path.open("xb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def _cleanup(paths: tuple[Path, ...]) -> None:
    failures: list[str] = []
    for path in paths:
        for _ in range(3):
            try:
                path.unlink(missing_ok=True)
            except (OSError, KeyboardInterrupt, SystemExit):
                continue
            break
        if path.exists():
            failures.append(path.name)
    if failures:
        raise ReportPublicationError(
            f"could not remove transaction artifacts: {', '.join(failures)}"
        )


def _replace(source: Path, destination: Path) -> None:
    os.replace(source, destination)  # noqa: PTH105 - fault-injection boundary


def _restore_output(destination: Path, backup: Path, existed: bool) -> str | None:
    if not existed:
        for _ in range(3):
            try:
                destination.unlink(missing_ok=True)
            except (OSError, KeyboardInterrupt, SystemExit) as error:
                if not destination.exists():
                    return None
                last_error = error
                continue
            return None
        return f"{destination.name}: {type(last_error).__name__}"

    last_error: OSError | KeyboardInterrupt | SystemExit | None = None
    for _ in range(3):
        if not backup.exists():
            if destination.exists():
                return None
            return f"lost original {destination.name}"
        try:
            _replace(backup, destination)
        except (OSError, KeyboardInterrupt, SystemExit) as error:
            if not backup.exists() and destination.exists():
                return None
            last_error = error
            continue
        return None
    return f"{destination.name}: {type(last_error).__name__}"


def _rollback(
    finals: tuple[Path, Path],
    temps: tuple[Path, Path],
    backups: tuple[Path, Path],
    existed: tuple[bool, bool],
) -> None:
    failures = [
        failure
        for final, backup, had_file in zip(finals, backups, existed, strict=True)
        if (failure := _restore_output(final, backup, had_file)) is not None
    ]
    try:
        _cleanup(temps)
    except ReportPublicationError as error:
        failures.append(str(error))
    if not failures:
        try:
            _cleanup(backups)
        except ReportPublicationError as error:
            failures.append(str(error))
    if failures:
        raise ReportPublicationError("report rollback failed: " + "; ".join(failures))


def write_report_pair(
    base_path: str | os.PathLike[str], payload: dict[str, Any]
) -> tuple[Path, Path]:
    base = Path(base_path)
    _validate_base(base)
    finals = (base.with_suffix(".json"), base.with_suffix(".md"))
    if finals[0] == finals[1]:
        raise ValueError("report paths must be distinct")
    json_bytes = (json.dumps(payload, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode(
        "ascii"
    )
    markdown_bytes = render_markdown(payload).encode("ascii", "xmlcharrefreplace")
    token = uuid.uuid4().hex
    temps = tuple(path.with_name(path.name + f".{token}.tmp") for path in finals)
    backups = tuple(path.with_name(path.name + f".{token}.bak") for path in finals)
    existed = tuple(path.exists() for path in finals)
    try:
        _write_new(temps[0], json_bytes)
        _write_new(temps[1], markdown_bytes)
        for final, backup, had_file in zip(finals, backups, existed, strict=True):
            if had_file:
                _replace(final, backup)
        for temp, final in zip(temps, finals, strict=True):
            _replace(temp, final)
    except BaseException as error:
        try:
            _rollback(finals, temps, backups, existed)
        except ReportPublicationError as rollback_error:
            raise rollback_error from error
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            raise
        raise ReportPublicationError("report pair publication failed") from error
    _cleanup(backups)
    return finals
