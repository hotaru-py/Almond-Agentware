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
