#!/usr/bin/env python3
"""Builds dist/rule-check.zip from an explicit include list (standard library only, deterministic order and timestamps).
Run through the Docker wrapper (`make package`):  ./dev/run.sh python3 /skill/dev/package.py /work/dist/rule-check.zip
Top-level folder inside the zip: rule-check/ (SKILL.md is rule-check/SKILL.md). Not shipped: README.md (repo-level), tests, dev/ (Docker wrapper, images, packager), .github/."""
import sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INCLUDE = ["SKILL.md", "LICENSE", "THIRD_PARTY_NOTICES.md", "scripts", "templates", "reference"]
SKIP = {"__pycache__", ".git"}
# Everything under dev/ (Docker wrapper, images, packager), tests/ and .github/ is repository tooling: not in the INCLUDE list.


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "dist/rule-check.zip")
    out.parent.mkdir(parents=True, exist_ok=True)
    files = []
    for item in INCLUDE:
        p = ROOT / item
        if p.is_dir():
            files += [f for f in sorted(p.rglob("*")) if f.is_file() and not (SKIP & set(f.parts)) and f.suffix != ".pyc"]
        elif p.is_file():
            files.append(p)
        else:
            sys.exit(f"missing include: {item}")
    names = [f.relative_to(ROOT).as_posix() for f in files]
    assert not [n for n in names if n.startswith(("dev/", "docker/", ".github/", "tests/"))], "repository tooling must not be packaged"
    import re
    desc = re.search(r"^description: (.*)$", (ROOT / "SKILL.md").read_text(encoding="utf-8"), re.M).group(1)
    assert len(desc) <= 1024, f"SKILL.md description is {len(desc)} chars (limit 1024)"
    big = [f"{n} ({f.stat().st_size} B)" for f, n in zip(files, names) if n.startswith("reference/steps/") and f.stat().st_size > 4096]
    assert not big, f"step files over 4 KB, split them: {big}"
    docs = [f for f, n in zip(files, names) if n == "SKILL.md" or n.startswith("reference/")]
    broken = sorted({r for f in docs for r in re.findall(r"reference/[\w./-]+\.md", f.read_text(encoding="utf-8")) if r not in names})
    assert not broken, f"skill documents point to files that are not packaged: {broken}"
    sys.path.insert(0, str(ROOT / "scripts"))
    import instructions
    assert not instructions.over(), f"instruction text over {instructions.LIMIT} B: {instructions.over()}"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            info = zipfile.ZipInfo(f"rule-check/{f.relative_to(ROOT).as_posix()}", date_time=(2026, 1, 1, 0, 0, 0))
            info.external_attr = (0o755 if f.suffix in (".sh", ".py") else 0o644) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, f.read_bytes())
    print(f"{out}: {len(files)} files")


if __name__ == "__main__":
    main()
