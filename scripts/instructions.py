#!/usr/bin/env python3
"""The instruction text a run loads into the context, in bytes, per mode and profile (standard library only): at most 20 KB.
  instructions.py [--profile name] [--mode document|update|code]     without flags: every combination
Counted: SKILL.md, the profile file, the files its table sends the mode to, and the check questions rc.py prints with the candidates."""
import argparse, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIMIT = 20 * 1024
MODES = {"document": [],
         # the widest document run: an update with a process model, review comments and fixes
         "update": ["reference/steps/process-model.md", "reference/steps/process-model-update.md", "reference/steps/6-reviews.md",
                    "templates/per_person.md", "reference/steps/8-fixes.md"],
         "code": ["reference/steps/k-code.md"]}


def files(mode, profile):
    return [ROOT / "SKILL.md", ROOT / "reference" / "profiles" / f"{profile}.md", *[ROOT / f for f in MODES[mode]]]


def loaded(mode, profile):
    """Bytes of instruction text a run of this mode and profile (several: "a,b") reads."""
    import rc
    first, *more = [p.strip() for p in profile.split(",")]
    paths = files(mode, first) + [ROOT / "reference" / "profiles" / f"{p}.md" for p in more]
    printed = 0 if mode == "code" else sum(len(q.encode("utf-8")) for q in rc.ASK.values())
    return sum(p.stat().st_size for p in paths if p.exists()) + printed


def profiles_available():
    return sorted(p.stem for p in (ROOT / "reference" / "profiles").glob("*.md"))


def over():
    return [(m, p, loaded(m, p)) for m in MODES for p in profiles_available() if loaded(m, p) > LIMIT]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile"); ap.add_argument("--mode", choices=MODES)
    a = ap.parse_args()
    for m in [a.mode] if a.mode else MODES:
        print(f"{m:9}" + "  ".join(f"{p}={loaded(m, p)}" for p in ([a.profile] if a.profile else profiles_available())))
    sys.exit(f"over {LIMIT} B: {over()}" if over() else 0)


if __name__ == "__main__":
    main()
