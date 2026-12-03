#!/usr/bin/env python3
"""The cost summary of a report (standard library only). Each number says where it comes from: MEASURED by the scripts (calls and
characters they showed), RECORDED by the model (pages read as images, full-page reads), ESTIMATED (the reading plan)."""
import json
from pathlib import Path
import progress


def read(path, default):
    p = Path(path)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def section(work):
    work = Path(work)
    steps = progress.load(work / "progress.json").get("cost", {})
    log = read(work / "visual_log.json", [])
    images = sum(1 for r in log if r.get("checked") is True)
    full = read(work / "reads.json", [])
    plan = read(work / "read_plan.json", None)
    out = ["## Cost summary", "Measured by the scripts (up to this call), per workflow step:", "| Step | Script calls | Characters shown | Characters produced |",
           "|---|---|---|---|"]
    for name, c in sorted(steps.items()):
        out.append(f"| {name} | {c['calls']} | {c['printed_chars']} | {c['output_chars']} |")
    total = {k: sum(c[k] for c in steps.values()) for k in ("calls", "printed_chars", "output_chars")}
    out.append(f"| total | {total['calls']} | {total['printed_chars']} | {total['output_chars']} |")
    out.append(f"- Recorded: {images} page(s) read as images (visual log); {len(full)} full-page text read(s), {sum(r['chars'] for r in full)} characters")
    if plan:
        out.append(f"- Estimated: reading plan {plan['read_chars']} characters of target lines, "
                   f"{len(plan.get('document_wide', []))} document-wide rule(s) searched (whole target text {plan['full_text_chars']})")
    out.append("- Not measured: the model's own file reads of instructions and sources")
    return out + [""]
