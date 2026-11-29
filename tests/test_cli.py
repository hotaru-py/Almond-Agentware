"""CLI smoke tests: the CLI exists and lists every command."""

from typer.testing import CliRunner

from almond.cli import app

runner = CliRunner()

TOP_LEVEL = ["run", "watch", "demo", "extract", "stop", "resume", "approve", "monitor", "audit", "trap", "sandbox"]


def test_help_lists_all_commands():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for cmd in TOP_LEVEL:
        assert cmd in result.output, f"missing command: {cmd}"


def test_version():
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert "almond" in result.output


def test_ollama_url_normalisation():
    from almond.doctor import ollama_url
    assert ollama_url(None, None) == "http://localhost:11434"
    assert ollama_url(None, "0.0.0.0:11434") == "http://127.0.0.1:11434"
    assert ollama_url(None, "127.0.0.1:11500") == "http://127.0.0.1:11500"
    assert ollama_url("http://box:11434/v1", "ignored") == "http://box:11434"


def test_doctor_reports_and_never_crashes(tmp_path, monkeypatch):
    monkeypatch.setenv("ALMOND_HOME", str(tmp_path))
    monkeypatch.setenv("ALMOND_LLM", "scripted")
    monkeypatch.setenv("ALMOND_SANDBOX_URL", "http://127.0.0.1:9")
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "Python" in result.output and "scripted" in result.output and "Ready" in result.output
