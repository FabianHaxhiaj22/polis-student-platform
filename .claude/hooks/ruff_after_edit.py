"""Claude Code PostToolUse hook: ruff format + ruff check --fix on the edited .py file only.

Reads the hook JSON from stdin (tool_input.file_path). Silent when all is well.
If lint problems remain that ruff can't fix, prints a short list to stderr and exits 2,
which shows it to Claude (the edit has already happened, nothing is blocked).
Any other failure (no uv, ruff crash) is reported briefly and never blocks.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

MAX_LINES = 15


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return 0
    path = (data.get("tool_input") or {}).get("file_path") or ""
    if not path.endswith(".py") or not Path(path).is_file():
        return 0

    base = ["uv", "run", "--quiet", "ruff"]
    cwd = os.environ.get("CLAUDE_PROJECT_DIR") or None  # so uv finds pyproject.toml
    try:
        # --force-exclude keeps pyproject excludes (e.g. migrations) even for explicit paths.
        subprocess.run(  # noqa: S603 (fixed argv, no shell)
            [*base, "format", "--quiet", "--force-exclude", path],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
            cwd=cwd,
        )
        check = subprocess.run(  # noqa: S603 (fixed argv, no shell)
            [
                *base,
                "check",
                "--fix",
                "--quiet",
                "--force-exclude",
                # Unused imports/variables are left for pre-commit and CI: mid-task they are
                # usually code Claude is about to use, and auto-removing them causes churn.
                "--ignore",
                "F401,F841",
                "--output-format",
                "concise",
                path,
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
            cwd=cwd,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"ruff hook skipped: {exc}", file=sys.stderr)
        return 1  # non-blocking error

    if check.returncode == 0:
        return 0
    lines = (check.stdout + check.stderr).strip().splitlines()
    shown = "\n".join(lines[:MAX_LINES])
    more = f"\n... {len(lines) - MAX_LINES} more" if len(lines) > MAX_LINES else ""
    print(f"ruff found issues it could not fix in {path}:\n{shown}{more}", file=sys.stderr)
    return 2 if check.returncode == 1 else 1


if __name__ == "__main__":
    sys.exit(main())
