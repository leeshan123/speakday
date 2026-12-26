"""Audit Git's index before publishing. Never print matching values."""

from pathlib import Path
import re
import subprocess
import sys


def git(*args):
    return subprocess.check_output(["git", *args])


def main():
    rules = {
        "private link": r"(?:notion\.(?:so|com)/|chatgpt\.com/(?:c|share|space)/|drive\.google\.com/|docs\.google\.com/)",
        "local path": r"(?:[/]Users/[^/\s]+/|[/]home/[^/\s]+/|[/]var/folders/)",
        "credential": r"(?:sk-(?:proj-)?[a-zA-Z0-9_-]{24,}|gh[pousr]_[a-zA-Z0-9]{30,}|github_pat_[\w-]{28,}|AKIA[A-Z0-9]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|eyJ[\w-]{15,}\.[\w-]{10,}\.[\w-]{12,}|xox[baprs]-[\w-]{16,})",
        "literal authorization": r"(?i)bearer\s+[a-z0-9._-]{24,}",
        "contact": r"\b[\w.+-]+@(?!example\.(?:com|invalid)\b|users\.noreply\.github\.com)[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b",
    }
    files = git("ls-files", "-sz").split(b"\0")
    blocked = []
    for record in filter(None, files):
        meta, path = record.decode().split("\t", 1)
        mode, oid, _ = meta.split()
        f = Path(path)
        if (
            mode not in ("100644", "100755")
            or (
                f.parts[0] in ("data", "public")
                and path
                not in (
                    "data/demo-exams.json",
                    "public/mark.svg",
                    "public/run.svg",
                    "public/scene3.svg",
                    "public/scene4.svg",
                    "public/pcm.js",
                )
            )
            or subprocess.run(
                ["git", "check-ignore", "-q", "--no-index", "--", path]
            ).returncode
            != 1
        ):
            blocked.append((path, "excluded path or non-regular file"))
            continue
        raw = git("cat-file", "blob", oid)
        if len(raw) > 512 * 1024 or b"\x00" in raw:
            blocked.append((path, "binary or unusually large file"))
            continue
        for name, pattern in rules.items():
            if re.search(pattern, raw.decode("utf-8")):
                blocked.append((path, name))
    for path, reason in blocked:
        print(f"Review {path} ({reason})", file=sys.stderr)
    print(f"Index checked: {len(files) - 1} files, {len(blocked)} warnings")
    return int(bool(blocked))


if __name__ == "__main__":
    sys.exit(main())
