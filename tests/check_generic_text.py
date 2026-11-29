#!/usr/bin/env python3
"""Fails when a file outside the profiles and the tests carries a constant of one particular document or document type."""
import re, subprocess, sys
from pathlib import Path
REPO = Path(__file__).resolve().parent.parent
RX = re.compile(r"(?i:erasmus)|\bPAR(?:\b|\.pdf)|\bSRS(?:\b|_)|\bUC\b|\bUC-|\b(?:N?FR|QR|IC|BR|SP)-(?:\d|[A-Z]\.|x)|\bS-(?:\d|x\.y)|\bECTS\b|\bAKTS\b|(?i:nomination)|(?i:aday göster)")
ALLOWED = ("reference/profiles/", "tests/", ".git/", "dist/")
files = [p for p in sorted(REPO.rglob("*")) if p.is_file() and not p.relative_to(REPO).as_posix().startswith(ALLOWED)
         and p.suffix in (".py", ".md", ".json", ".yaml", ".yml", ".sh", "") and "__pycache__" not in p.parts]
hits = [f"{p.relative_to(REPO).as_posix()}:{n}: {l.strip()[:120]}" for p in files for n, l in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1) if RX.search(l)]
print(f"grep for document-specific constants outside reference/profiles/ and tests/ ({len(files)} files): {len(hits)} hit(s)")
for h in hits:
    print("  " + h)
sys.exit(1 if hits else 0)
