"""Filesystem layout and the clock.

Every runtime folder hangs off one home directory (default: the repo root, override with
ALMOND_HOME, which is what tests use). Resolved per call, so changes to the environment take effect.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def resource(*parts: str) -> Path:
    """A file shipped in the repo (seed data, fixtures, config)."""
    return REPO_ROOT.joinpath(*parts)


def today() -> date:
    """Today's date, or ALMOND_TODAY (YYYY-MM-DD) for reproducible tests and demos."""
    pinned = os.environ.get("ALMOND_TODAY")
    return date.fromisoformat(pinned) if pinned else date.today()


@dataclass(frozen=True)
class Paths:
    home: Path

    @classmethod
    def from_env(cls) -> "Paths":
        return cls(Path(os.environ.get("ALMOND_HOME") or REPO_ROOT).resolve())

    @property
    def state(self) -> Path:
        return self.home / "state"

    @property
    def inbox(self) -> Path:
        return self.home / "inbox"

    @property
    def archive(self) -> Path:
        return self.home / "archive"

    @property
    def quarantine(self) -> Path:
        return self.home / "quarantine"

    @property
    def out(self) -> Path:
        return self.home / "out"

    @property
    def runs(self) -> Path:
        return self.home / "runs"

    @property
    def sandbox_state(self) -> Path:
        return self.state / "sandbox.json"

    @property
    def approval_token(self) -> Path:
        """Human-side secret. Read only by `almond approve`/`resume` and the dashboard, never by the agent."""
        return self.state / "approval_token"

    @property
    def stop_file(self) -> Path:
        return self.state / "STOP"

    def runtime_dirs(self) -> list[Path]:
        """Folders wiped by `almond sandbox reset` (runs/ is kept: traces are history)."""
        return [self.inbox, self.archive, self.quarantine, self.out]
