#!/usr/bin/env python3
"""The instruction text a run loads into the context, in bytes, per mode and profile (standard library only): under 20 000.
  instructions.py [--profile name] [--mode document|model|update|code]     without flags: every combination
Counted: SKILL.md, every file its table (and those files) send the mode to, the check questions rc.py prints, and for a document run the
profile's check bullets (rc.py prints them; the profile file itself is read only in code mode)."""
import argparse, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIMIT = 20000
FIXES = ["reference/steps/8-fixes.md"]
MODES = {"document": FIXES,
         # building a process model
         "model": ["reference/steps/process-model.md", "reference/modeling-guide.md", "templates/process_model.schema.yaml",
                   "templates/invariants.schema.yaml", *FIXES],
         # a new version of a document that has a model
         "update": ["reference/steps/process-model.md", "reference/steps/process-model-update.md", *FIXES],
         "code": ["reference/steps/k-code.md"]}


def loaded(mode, profile):
    """Bytes of instruction text a run of this mode and profile (several: "a,b") reads."""
    names = [p.strip() for p in profile.split(",")]
    total = sum((ROOT / f).stat().st_size for f in ["SKILL.md", *MODES[mode]])
    for p in names:
        f = ROOT / "reference" / "profiles" / f"{p}.md"
        if not f.exists():
            continue
        text = f.read_text(encoding="utf-8")
        total += f.stat().st_size if mode == "code" else sum(len(l.encode("utf-8")) for l in re.findall(r"^- \*\*[\w-]+\*\* — .+$", text, re.M))
    if mode != "code":
        import rc
        total += sum(len(q.encode("utf-8")) for q in rc.ASK.values()) + len(rc.REVIEW_ASK.encode("utf-8"))
    return total


def profiles_available():
    return sorted(p.stem for p in (ROOT / "reference" / "profiles").glob("*.md"))


def over():
    return [(m, p, loaded(m, p)) for m in MODES for p in profiles_available() if loaded(m, p) >= LIMIT]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile"); ap.add_argument("--mode", choices=MODES)
    a = ap.parse_args()
    for m in [a.mode] if a.mode else MODES:
        print(f"{m:9}" + "  ".join(f"{p}={loaded(m, p)}" for p in ([a.profile] if a.profile else profiles_available())))
    sys.exit(f"over {LIMIT} B: {over()}" if over() else 0)


if __name__ == "__main__":
    main()
