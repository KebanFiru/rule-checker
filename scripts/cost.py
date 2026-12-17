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
    data = progress.load(work / "progress.json")
    steps = data.get("cost", {})
    log = read(work / "visual_log.json", [])
    images = sum(1 for r in log if r.get("checked") is True)
    full = read(work / "reads.json", [])
    plan = read(work / "read_plan.json", None)
    keys = ("calls", "printed_chars", "read_chars", "output_chars", "image_pages")
    out = ["## Cost summary", "Measured by the scripts (up to this call), per workflow step. To read = shown, plus the log a script told to read; image pages = recorded in the visual log.",
           "| Step | Script calls | Characters shown | Characters to read | Characters produced | Image pages |", "|---|---|---|---|---|---|"]
    for name, c in sorted(steps.items()):
        out.append(f"| {name} | " + " | ".join(str(c.get(k, 0)) for k in keys) + " |")
    out.append("| total | " + " | ".join(str(sum(c.get(k, 0) for c in steps.values())) for k in keys) + " |")
    out.append(f"- Recorded: {images} page(s) read as images (visual log); {len(full)} full-page text read(s), {sum(r['chars'] for r in full)} characters")
    if plan:
        out.append(f"- Estimated: reading plan {plan['read_chars']} characters of target lines, "
                   f"{len(plan.get('document_wide', []))} document-wide rule(s) searched (whole target text {plan['full_text_chars']})")
    out.append("- Not measured: the model's own Read calls, except those listed above as recorded")
    return out + totals(work, data) + [""]


def images_of(work):
    opened = sum(1 for r in read(work / "visual_log.json", []) if r.get("checked") is True)
    inv = read(work / "visual_inventory.json", {})
    return (f"{opened} of {len(inv.get('pages', []))} inventory page(s); the document(s) have {sum(d.get('pages_total', 0) for d in inv.get('documents', []))}"
            if inv else str(opened))


def totals(work, data):
    """Requests (estimated), characters read (measured/recorded) and instruction bytes (estimated)."""
    tools = data.get("tools")
    if not tools:
        return []
    import instructions
    mode = (data.get("run") or {}).get("mode")
    profile = ",".join(read(work / "profile.json", {}).get("profiles", [])) or "generic"
    try:
        loaded = instructions.loaded("code" if mode == "code-conformance" else "document", profile)
    except OSError:
        loaded = 0
    calls = tools["script_calls"] + (1 if (work / "rc_state.json").exists() else 0)          # + the running rc.py finish
    pages = 1 if tools["image_reads"] else 0          # all image reads go in one message
    return [f"- Tool calls so far: {calls} script call(s) (measured), {tools['file_reads']} file read(s), {tools['image_reads']} image read CALL(s) (recorded; one call shows up to 20 pages)",
            f"- Pages opened as images: {images_of(work)}",
            f"- Estimated model requests: {calls + tools['file_reads'] + pages} (one per script call and file read, one for all image reads)",
            f"- Characters read through the scripts: {tools['read_chars']} (measured); parts sent: {tools['sent_chars']} (recorded)",
            f"- Instruction text loaded: {loaded} bytes (estimated: the files this mode and profile name)"]
