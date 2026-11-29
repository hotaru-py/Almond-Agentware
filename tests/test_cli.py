"""Phase 0 smoke tests: the CLI exists, lists every planned command, and stubs fail loudly."""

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


def test_unimplemented_commands_exit_nonzero():
    # A stub must never look like a success.
    result = runner.invoke(app, ["watch"])
    assert result.exit_code == 2
