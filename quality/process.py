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
    # Arguments are a list and there is no shell, so nothing is interpreted.
    return subprocess.run(  # nosemgrep
        [executable, *command[1:]],  # nosemgrep
        cwd=cwd,
        capture_output=capture,
        text=True,
        check=False,
        timeout=timeout,
    )
