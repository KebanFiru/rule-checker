#!/usr/bin/env python3
"""Which rules a code-conformance run covers (standard library only): an existing register is reused, never rebuilt.
Filters: rule ids, reference sections, document IDs, or the part of one person in an earlier report. A rule marked "manual": true, or ➖ in
the earlier report, is not carried to the code; everything left out is listed with the reason."""
import re
from pathlib import Path
from matrix import load_rules

ANY_ID = r"(?<![\w-])[A-Z]{1,6}-(?:[A-Z]\.)?\d+(?:\.\d+)*"          # rule IDs and document IDs alike
ROW = re.compile(r"^\|\s*([A-Z][A-Z0-9-]*-\d+)\s*\|([^\n]*)$", re.M)


def part_of(report, person):
    """The text under the headings that name the person (to the next heading of the same level), and table rows naming them."""
    lines = report.splitlines()
    out, level = [], 0
    for line in lines:
        m = re.match(r"(#+)\s", line)
        if m and level and len(m.group(1)) <= level:
            level = 0
        if m and person.lower() in line.lower():
            level = level or len(m.group(1))
        if level or (line.startswith("|") and person.lower() in line.lower()):
            out.append(line)
    return "\n".join(out)


def select(rules_file, report=None, person=None, only=None, sections=None, doc_ids=None):
    """{"rules": [...in scope], "excluded": [{"id","why"}], "filters": [...]}"""
    rules = load_rules(rules_file)
    text = Path(report).read_text(encoding="utf-8") if report else ""
    not_applicable = {m.group(1) for m in ROW.finditer(text) if "➖" in "|".join(m.group(2).split("|")[:3])}
    mine = None
    if person:
        if not report:
            raise SystemExit("--person needs --report (the earlier report that lists the person's part)")
        part = part_of(text, person)
        mine = set(re.findall(ANY_ID, part))
        if not mine:
            raise SystemExit(f"no rule or document ID found in the part of {person!r} of {report}")
    kept, excluded = [], []
    for r in rules:
        src = r.get("source") or {}
        said = " ".join(str(x) for x in (r["id"], src.get("quote", ""), r.get("scope", ""), r.get("doc_id", ""), " ".join(map(str, r.get("keywords", [])))))
        names = lambda ids: any(re.search(rf"(?<![\w-]){re.escape(i)}(?![\w.]*\d)", said) for i in ids)
        why = ""
        if mine is not None and not names(mine):
            why = f"not in the part of {person}"
        elif only and r["id"] not in only:
            why = "not among the selected rules"
        elif sections and str(src.get("section", "")) not in sections:
            why = "not in the selected sections"
        elif doc_ids and not names(doc_ids):
            why = "names none of the selected IDs"
        elif r.get("manual"):
            why = "➖ manual or outside the system (marked in the register)"
        elif r["id"] in not_applicable:
            why = "➖ in the earlier report"
        (excluded.append({"id": r["id"], "why": why}) if why else kept.append(r))
    filters = [f"{k}: {v}" for k, v in (("report", report and Path(report).name), ("person", person), ("rules", only), ("sections", sections), ("IDs", doc_ids)) if v]
    return {"register": Path(rules_file).name, "rules": kept, "excluded": excluded, "filters": filters}
