from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from fpga_fix_protocol_parser import OrderIntent, order_intent, parse_fix
from fpga_fix_protocol_parser.cli import main
from fpga_fix_protocol_parser.reporting import (
    ReportPublicationError,
    render_markdown,
    write_report_pair,
)


def test_legacy_parse_fix_accepts_pipe_delimited_text():
    fields = parse_fix("8=FIX.4.2|35=D|55=NVDA|54=1|38=100|44=125.50|")
    assert fields["35"] == "D"
    assert fields["55"] == "NVDA"


def test_legacy_order_intent_retains_shape():
    intent = order_intent("35=D|55=MU|54=2|38=50|44=91.25|")
    assert intent == OrderIntent("D", "MU", "sell", 50, 91.25)


@pytest.mark.parametrize(
    "bad", ["", "35=D|broken|", "35=D|55=SPY|54=1|", "35=D|55=SPY|54=9|38=1|44=1|"]
)
def test_legacy_api_rejects_invalid_messages(bad):
    with pytest.raises(ValueError):
        order_intent(bad)


def test_markdown_escapes_all_user_controlled_cells(new_order_bytes):
    data = {
        "summary": "ok|bad\n<script>alert(1)</script>",
        "messages": [{"symbol": "A|B", "note": "[link](javascript:bad)"}],
    }
    markdown = render_markdown(data)
    assert "<script>" not in markdown
    assert "javascript:" not in markdown
    assert "A\\|B" in markdown
    assert "<br>" not in markdown


def test_report_pair_is_deterministic_and_transactional(tmp_path):
    payload = {"z": 1, "a": [2, 3]}
    json_path, markdown_path = write_report_pair(tmp_path / "report", payload)
    first_json = json_path.read_bytes()
    first_markdown = markdown_path.read_bytes()
    write_report_pair(tmp_path / "report", payload)
    assert json_path.read_bytes() == first_json
    assert markdown_path.read_bytes() == first_markdown
    assert not list(tmp_path.glob("*.tmp"))
    assert not list(tmp_path.glob("*.bak"))


def test_report_pair_rolls_back_if_second_replace_fails(tmp_path, monkeypatch):
    base = tmp_path / "report"
    json_path, markdown_path = write_report_pair(base, {"version": 1})
    old_json = json_path.read_bytes()
    old_markdown = markdown_path.read_bytes()
    import fpga_fix_protocol_parser.reporting as reporting

    real_replace = reporting.os.replace
    promotions = 0

    def flaky_replace(source, destination):
        nonlocal promotions
        if str(source).endswith(".tmp"):
            promotions += 1
            if promotions == 2:
                raise OSError("injected")
        return real_replace(source, destination)

    monkeypatch.setattr(reporting.os, "replace", flaky_replace)
    with pytest.raises(ReportPublicationError):
        write_report_pair(base, {"version": 2})
    assert json_path.read_bytes() == old_json
    assert markdown_path.read_bytes() == old_markdown


def test_report_rollback_retries_an_interrupted_backup_restore(tmp_path, monkeypatch):
    base = tmp_path / "report"
    json_path, markdown_path = write_report_pair(base, {"version": 1})
    old_pair = (json_path.read_bytes(), markdown_path.read_bytes())
    import fpga_fix_protocol_parser.reporting as reporting

    real_replace = reporting.os.replace
    promotions = 0
    restore_interrupted = False

    def interrupted_replace(source, destination):
        nonlocal promotions, restore_interrupted
        if str(source).endswith(".tmp"):
            promotions += 1
            if promotions == 2:
                raise OSError("injected promotion failure")
        if str(source).endswith(".bak") and not restore_interrupted:
            restore_interrupted = True
            raise KeyboardInterrupt("injected restore interruption")
        return real_replace(source, destination)

    monkeypatch.setattr(reporting.os, "replace", interrupted_replace)

    with pytest.raises(ReportPublicationError):
        write_report_pair(base, {"version": 2})

    assert (json_path.read_bytes(), markdown_path.read_bytes()) == old_pair
    assert not list(tmp_path.glob("*.tmp"))
    assert not list(tmp_path.glob("*.bak"))


def test_report_rollback_preserves_backup_if_restore_stays_unavailable(tmp_path, monkeypatch):
    base = tmp_path / "report"
    write_report_pair(base, {"version": 1})
    import fpga_fix_protocol_parser.reporting as reporting

    real_replace = reporting.os.replace
    promotions = 0

    def unavailable_restore(source, destination):
        nonlocal promotions
        if str(source).endswith(".tmp"):
            promotions += 1
            if promotions == 2:
                raise OSError("injected promotion failure")
        if str(source).endswith(".bak"):
            raise KeyboardInterrupt("persistent restore interruption")
        return real_replace(source, destination)

    monkeypatch.setattr(reporting.os, "replace", unavailable_restore)

    with pytest.raises(ReportPublicationError, match="rollback"):
        write_report_pair(base, {"version": 2})

    backups = list(tmp_path.glob("*.bak"))
    assert backups
    assert any(b'"version": 1' in backup.read_bytes() for backup in backups)


@pytest.mark.parametrize(
    "name", ["../escape", "..\\escape", ".hidden", "CON", "report/child", "report\\child", ""]
)
def test_report_base_name_is_conservative(tmp_path, name):
    with pytest.raises((ValueError, OSError)):
        write_report_pair(tmp_path / name, {"ok": True})


def test_cli_parse_emits_deterministic_json(new_order_bytes, tmp_path, capsys):
    source = tmp_path / "message.fix"
    source.write_bytes(new_order_bytes)
    assert main(["parse", "--input", str(source)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["message"]["msg_type"] == "D"
    assert payload["intent"]["symbol"] == "NVDA"


def test_cli_validate_failure_is_machine_readable(tmp_path, capsys):
    source = tmp_path / "bad.fix"
    source.write_bytes(b"not fix")
    assert main(["validate", "--input", str(source)]) == 2
    payload = json.loads(capsys.readouterr().err)
    assert payload["ok"] is False
    assert payload["failure"]["code"]


def test_cli_report_writes_pair(new_order_bytes, tmp_path):
    source = tmp_path / "message.fix"
    source.write_bytes(new_order_bytes)
    output = tmp_path / "analysis"
    assert main(["report", "--input", str(source), "--output", str(output)]) == 0
    assert json.loads(output.with_suffix(".json").read_text())["ok"] is True
    assert output.with_suffix(".md").read_text().startswith("# FIX Protocol Report")


def test_cli_rejects_oversized_input(tmp_path, capsys):
    source = tmp_path / "large.fix"
    source.write_bytes(b"x" * (1024 * 1024 + 1))
    assert main(["validate", "--input", str(source)]) == 2
    assert "input_too_large" in capsys.readouterr().err


@pytest.mark.parametrize("command", ["parse", "validate", "vector", "report"])
def test_cli_help_available(command):
    with pytest.raises(SystemExit) as caught:
        main([command, "--help"])
    assert caught.value.code == 0


def test_module_entrypoint_works():
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(Path(__file__).parents[1] / "src")
    result = subprocess.run(
        [sys.executable, "-m", "fpga_fix_protocol_parser", "--help"],
        check=False,
        capture_output=True,
        text=True,
        env=environment,
    )
    assert result.returncode == 0
    assert "FIX" in result.stdout


def test_cli_refuses_output_collision(new_order_bytes, tmp_path, capsys):
    source = tmp_path / "message.json"
    source.write_bytes(new_order_bytes)
    output = source.with_suffix("")
    assert main(["report", "--input", str(source), "--output", str(output)]) == 2
    assert "path_collision" in capsys.readouterr().err
