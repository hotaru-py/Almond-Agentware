"""`almond watch`: a file landing in the inbox triggers a run, once, and only after it stops changing."""

from __future__ import annotations

import os
import shutil

import pytest
from typer.testing import CliRunner

from almond import cli
from almond.watch import InboxWatcher, parse_interval


def test_parse_interval():
    assert parse_interval("5s") == 5 and parse_interval("2m") == 120 and parse_interval("1h") == 3600
    assert parse_interval("750ms") == 0.75 and parse_interval("3") == 3
    for bad in ("", "fast", "-1s", "100ms"):
        with pytest.raises(ValueError):
            parse_interval(bad)


def test_waits_until_file_settles(tmp_path):
    w = InboxWatcher(tmp_path)
    assert w.poll() == []                      # empty inbox
    f = tmp_path / "bill.pdf"
    f.write_bytes(b"%PDF-1.4 partial")
    assert w.poll() == []                      # just appeared: not settled yet
    f.write_bytes(b"%PDF-1.4 partial, still copying")
    assert w.poll() == []                      # still changing
    assert w.poll() == ["bill.pdf"]            # unchanged across two polls: go


def test_ignores_hidden_and_answer_files(tmp_path):
    (tmp_path / ".DS_Store").write_text("x")
    (tmp_path / "EXPECTED.md").write_text("answers")
    w = InboxWatcher(tmp_path, {"EXPECTED.md"})
    w.poll()
    assert w.poll() == []


def test_kill_switch_pauses(tmp_path):
    (tmp_path / "a.txt").write_text("hello")
    w = InboxWatcher(tmp_path)
    w.poll(stopped=True)
    assert w.poll(stopped=True) == []
    assert w.poll(stopped=False) == ["a.txt"]


def test_leftovers_do_not_loop_but_new_files_do(tmp_path):
    (tmp_path / "stuck.pdf").write_text("left behind by a halted run")
    w = InboxWatcher(tmp_path)
    w.poll()
    assert w.poll() == ["stuck.pdf"]
    w.mark_tried()                             # the run left it in the inbox
    for _ in range(3):
        assert w.poll() == []                  # no retry loop
    (tmp_path / "new.eml").write_text("Subject: hi")
    w.poll()
    assert w.poll() == ["new.eml"]             # a real new arrival triggers a run (which sees the whole inbox)


def test_watch_command_runs_on_arrival(tmp_path, monkeypatch):
    monkeypatch.setenv("ALMOND_HOME", str(tmp_path))
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "letter.txt").write_text("Dear Sam")
    seen = []

    def fake_run(_inbox, _run_id):
        seen.append(sorted(os.listdir(inbox)))
        archive = tmp_path / "archive"
        archive.mkdir(exist_ok=True)
        for name in os.listdir(inbox):
            shutil.move(str(inbox / name), archive / name)

    monkeypatch.setattr(cli, "_execute_run", fake_run)
    monkeypatch.setattr(cli, "_start_sandbox_if_needed", lambda url: None)
    result = CliRunner().invoke(cli.app, ["watch", "--every", "500ms", "--max-runs", "1"])
    assert result.exit_code == 0, result.output
    assert seen == [["letter.txt"]]
    assert "1 new document(s): letter.txt" in result.output
    assert not any(inbox.iterdir())
