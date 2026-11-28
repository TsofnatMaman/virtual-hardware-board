"""The one place the quality tools start other programs (fixed arguments, no shell)."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path


def run(
    command: Sequence[str],
    cwd: Path,
    *,
    capture: bool = True,
    timeout: float | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run `command` without a shell; the caller reads the exit code."""
    executable = shutil.which(command[0])
    if executable is None:
        raise FileNotFoundError(f"program not found: {command[0]}")
    return subprocess.run(  # nosemgrep: arguments are a list, there is no shell
        [executable, *command[1:]],
        cwd=cwd,
        capture_output=capture,
        text=True,
        check=False,
        timeout=timeout,
    )
