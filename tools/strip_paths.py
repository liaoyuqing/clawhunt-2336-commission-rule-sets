"""Replace workstation absolute paths with stable placeholders in the evidence logs.

    python tools/strip_paths.py

pytest, pip and alembic print absolute paths of the files they touch.  Those
lines carry a local directory layout that has no meaning for a reviewer, so they
are normalised before anything is committed:

* .../<repo>/docs/checks/...  becomes <repo>/docs/checks/...
* a virtual environment or site-packages prefix becomes <python-env>

The match is done on "docs/checks" rather than on the repository name, so the
rewrite also works when the working copy contains non-ASCII characters whose
byte representation pytest echoes back differently from the shell.
"""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
TARGETS = sorted((ROOT / "docs" / "checks").glob("*.log"))

# the negative look-behind keeps the "e:" of "file:" from being read as a drive
CHECK_PREFIX = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/][^\r\n\"']*?docs[\\/]checks[\\/]")
ENV_PREFIX = re.compile(r"[A-Za-z]:[\\/][^\s\"']*?[\\/](?:Lib[\\/])?site-packages", re.IGNORECASE)


def scrub(text: str) -> str:
    text = CHECK_PREFIX.sub("<repo>/docs/checks/", text)
    return ENV_PREFIX.sub("<python-env>", text)


def main() -> int:
    changed = 0
    for path in TARGETS:
        original = path.read_text(encoding="utf-8", errors="replace")
        scrubbed = scrub(original)
        if scrubbed != original:
            path.write_text(scrubbed, encoding="utf-8")
            changed += 1
            print("scrubbed", path.relative_to(ROOT).as_posix())
    print("files changed:", changed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
