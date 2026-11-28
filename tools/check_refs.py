"""Verify that every file path mentioned in the docs actually exists in the tree.

    python tools/check_refs.py

A token counts as a path when it carries a known file extension.  Such a token
is accepted if it resolves relative to the repository root, relative to one of
the hint directories, or as a bare file name present anywhere in the tree.
Anything left over is reported and the script exits non-zero, so a renamed file
cannot silently leave the documentation pointing at nothing.
"""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = ["README.md", "docs/DESIGN.md", "docs/PR-NOTES.md", "docs/REVIEW.md"]
HINTS = ["", "docs/checks", "docs/screenshots", "app", "app/services", "app/schemas", "app/api", "tests", "tools", "alembic/versions"]
SKIP = {".git", ".local", "__pycache__", ".pytest_cache", "node_modules"}
EXTENSIONS = {
    "py", "md", "log", "json", "xml", "ini", "txt", "cfg", "toml", "yaml", "yml",
    "js", "css", "html", "png", "jpg", "svg", "csv", "sql", "sh", "example", "gitignore",
}
TOKEN = re.compile(r"`([^`\n]+)`")


def tree() -> tuple[set[str], set[str]]:
    paths, names = set(), set()
    for root, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for name in files:
            rel = os.path.relpath(os.path.join(root, name), ROOT).replace(os.sep, "/")
            paths.add(rel)
            names.add(name)
    return paths, names


def is_path(token: str) -> bool:
    if " " in token or token.startswith("http") or token.startswith("-"):
        return False
    if token.startswith("/"):
        # an API route such as /openapi.json, not a file in the tree
        return False
    if token.count(".") == 0:
        return False
    return token.rsplit(".", 1)[-1].lower() in EXTENSIONS


def main() -> int:
    paths, names = tree()
    refs: set[str] = set()
    for doc in DOCS:
        path = os.path.join(ROOT, doc)
        if not os.path.exists(path):
            continue
        for token in TOKEN.findall(open(path, encoding="utf-8").read()):
            token = token.strip().rstrip(".,;:")
            if is_path(token):
                refs.add(token)

    missing = []
    for ref in sorted(refs):
        if ref in paths or ref in names:
            continue
        if any((hint + "/" + ref).lstrip("/") in paths for hint in HINTS):
            continue
        missing.append(ref)

    print("files in tree:", len(paths))
    print("path-like tokens in docs:", len(refs))
    if missing:
        print("MISSING:")
        for item in missing:
            print("  " + item)
        return 1
    print("missing: none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
