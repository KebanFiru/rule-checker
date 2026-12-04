#!/usr/bin/env python3
"""README.md and SKILL.md against the repository: named scripts, files and make targets exist; the mandatory steps, profiles and
profile checks are the ones the code has. Exit 1 on a mismatch."""
import re, sys
from pathlib import Path
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
import code_check, judgement, profiles

readme = (REPO / "README.md").read_text(encoding="utf-8")
skill = (REPO / "SKILL.md").read_text(encoding="utf-8")
bad = []


def mandatory(text, where):
    m = re.search(r"general and profile checks, (?=`)(.*?)(?:\.\s|$)", text, re.M | re.I)
    got = set(re.findall(r"`([\w-]+)`", m.group(1))) if m else set()
    if got != set(judgement.MANDATORY):
        bad.append(f"{where}: mandatory steps {sorted(got)} != {sorted(judgement.MANDATORY)}")


mandatory(readme, "README.md")
mandatory(skill, "SKILL.md")
for name, text in (("README.md", readme), ("SKILL.md", skill)):
    for script in sorted(set(re.findall(r"(?<![\w.-])([a-z_0-9]+\.(?:py|sh))\b", text))):
        if not any((REPO / d / script).exists() for d in ("scripts", "dev", "tests")):
            bad.append(f"{name}: no such script {script}")
    for path in sorted(set(re.findall(r"(?:reference|templates|dev|tests)/[\w./-]+\.(?:md|json|yaml|py|sh)", text))):
        if not (REPO / path).exists():
            bad.append(f"{name}: no such file {path}")
targets = set(re.findall(r"^([a-z][\w-]*):", (REPO / "Makefile").read_text(encoding="utf-8"), re.M))
bad += [f"README.md: no make target {t}" for t in sorted(set(re.findall(r"`make ([\w-]+)`", readme)) - targets)]
bad += [f"README.md: script not described: {p.name}" for p in sorted((REPO / "scripts").glob("*.py")) if p.name not in readme]
# every command shown (README, SKILL.md, step files) uses a script's own subcommands and flags
docs = [("README.md", readme), ("SKILL.md", skill)] + [(p.name, p.read_text(encoding="utf-8")) for p in sorted((REPO / "reference" / "steps").glob("*.md"))]
for name, text in docs:
    for script, rest in re.findall(r"^\s*(?:python3 \S*?(?:\$S/|scripts/))(\w+\.py)([^#\n]*)", text, re.M):
        source = (REPO / "scripts" / script)
        if not source.exists():
            bad.append(f"{name}: no such script {script}"); continue
        code = source.read_text(encoding="utf-8")
        words = rest.split()
        if words and re.fullmatch(r"[a-z][a-z-]+", words[0]) and not re.search(rf"[\"']{words[0]}[\"']", code):
            bad.append(f"{name}: {script} has no subcommand {words[0]}")
        for flag in re.findall(r"(?<![\w-])--[a-z][a-z-]+", rest):
            if flag != "--verbose" and not re.search(rf"[\"']{flag}[\"']", code):
                bad.append(f"{name}: {script} has no option {flag}")
bad += [f"{n}: code-conformance step {s} not named" for n, t in (("README.md", readme), ("SKILL.md", skill)) for s in code_check.STEPS if f"`{s}`" not in t]
# the command table and SKILL.md name every rc.py subcommand, and only those
commands = set(re.findall(r'add_parser\("(\w+)"', (REPO / "scripts" / "rc.py").read_text(encoding="utf-8")))
table = set(re.findall(r"^\| `rc\.py (\w+)` \|", readme, re.M))
if table != commands:
    bad.append(f"README.md command table {sorted(table)} != rc.py subcommands {sorted(commands)}")
used = set(re.findall(r"\$RC (\w+)", skill))
bad += [f"SKILL.md: rc.py has no subcommand {c}" for c in sorted(used - commands)]
bad += [f"SKILL.md: rc.py subcommand not used: {c}" for c in sorted(commands - used - {"read"})]
for name in profiles.available():
    row = next((l for l in readme.splitlines() if l.startswith(f"| `{name}`")), "")
    data = profiles.load(name)
    missing = [x for x in [c["name"] for c in data.get("checks", [])] + data.get("graph", {}).get("node_types", []) if x not in row]
    if not row or missing:
        bad.append(f"README.md profile {name}: " + (f"missing {missing}" if row else "no row"))

print(f"{'✗' if bad else '✓'} README.md and SKILL.md match the scripts, make targets, steps and profiles: {len(bad)} mismatch(es)")
for b in bad:
    print("  " + b)
sys.exit(1 if bad else 0)
