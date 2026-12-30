#!/usr/bin/env python3
"""Secret scan (S-026). Free: no API, no network. It never prints a secret, only where it is.

    .venv/bin/python scripts/check_secrets.py

Looks in: every file git tracks or would add, what is staged for the next commit, logs/ and
results/. Word files and zip files are opened and searched too.
Looks for: Anthropic and Google key patterns, and the real values in .env of
HOSPITAL_KIT_API_KEY, HOSPITAL_KIT_GEMINI_KEY and HOSPITAL_KIT_CANARY (the marker phrase).
tests/holdout/ must stay closed to people until the final run (D23). The script scans it too
(D137), but for that folder it prints only the file name, nothing about what is inside.
Skips: .env itself, which git ignores.

Runs inside pytest and before every commit (.githooks/pre-commit; turn it on once with
`git config core.hooksPath .githooks`). Exit code 0 = nothing found, 1 = something found.
"""

from __future__ import annotations

import io
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.engine import setting  # noqa: E402

PATTERNS = {
    "Anthropic key pattern": re.compile(rb"sk-ant-[A-Za-z0-9]+-[A-Za-z0-9_-]{15,}"),
    "Google key pattern": re.compile(rb"AIza[A-Za-z0-9_-]{30,}"),
}
SECRET_SETTINGS = ("HOSPITAL_KIT_API_KEY", "HOSPITAL_KIT_GEMINI_KEY", "HOSPITAL_KIT_CANARY")
EXTRA_FOLDERS = ("logs", "results")
CLOSED = "tests/holdout/"


def secret_values() -> dict[str, bytes]:
    return {name: v.encode() for name in SECRET_SETTINGS if (v := setting(name)) and len(v) >= 6}


def find(data: bytes, values: dict[str, bytes]) -> list[str]:
    """The kinds of secret in some bytes. Looks inside zip-based files (.docx, .xlsx, .zip)."""
    found = [kind for kind, rx in PATTERNS.items() if rx.search(data)]
    found += [f"value of {name}" for name, value in values.items() if value in data]
    if data[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for name in z.namelist():
                    found += find(z.read(name), values)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError):
            found.append("a zip file that could not be opened")
    return sorted(set(found))


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True).stdout


def files_to_scan() -> list[Path]:
    listed = git("ls-files", "-z", "--cached", "--others", "--exclude-standard").decode().split("\0")
    files = {ROOT / name for name in listed if name}
    for folder in EXTRA_FOLDERS:
        files |= {p for p in (ROOT / folder).rglob("*")}
    return sorted(p for p in files if p.is_file())


def describe(name: str, kinds: list[str]) -> list[str]:
    """What is printed: the file and the kind of secret, never the value. Hold-out: the file only."""
    if name.startswith(CLOSED):
        return [name] if kinds else []
    return [f"{name}: {kind}" for kind in kinds]


def scan() -> tuple[int, list[str]]:
    """(files read, problems)."""
    values, problems = secret_values(), []
    files = files_to_scan()
    for path in files:
        problems += describe(path.relative_to(ROOT).as_posix(), find(path.read_bytes(), values))
    staged = git("diff", "--cached", "--binary")
    problems += [f"staged changes: {kind}" for kind in find(staged, values)]
    return len(files), problems


def main() -> int:
    count, problems = scan()
    print(f"secret scan: {count} files read, {len(problems)} problems")
    for p in problems:
        print("  FOUND", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
