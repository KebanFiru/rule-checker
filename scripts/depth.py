#!/usr/bin/env python3
"""How deep a run goes (standard library only). Chosen once at `progress.py start --depth` and fixed for the run.
  full      everything (default)
  standard  every rule; the visual pass only on pages with an image or a drawing
  quick     deterministic checks, check candidates, the rules a deterministic signal points at (❌/⚠️ candidates) and the rules of high
            importance; no visual pass; the graph skeleton only (section blocks are not read)
A rule outside the depth gets a ⏭️ row (written by `matrix.py depth`, never by hand): not judged, counted, and said at the top.
"""
from pathlib import Path
import progress

LEVELS = ("quick", "standard", "full")
NOT_JUDGED = "⏭️"


def of(work):
    return progress.load(Path(work) / "progress.json").get("depth") or "full"


def signals(work, rules):
    """{rule id: why a deterministic result points at it}."""
    import checks, param_check, prefixes, profiles, scanners
    from id_index import parse_lines
    from matrix import keywords
    work = Path(work)
    out = {}
    target, _ = prefixes.texts(work)
    lines = [t.lower() for f in target if Path(f).exists() for _, t in parse_lines(f)]
    conflicts = {c["concept"] for c in (checks.read(work / "params.json") or {}).get("conflicts", [])}
    concepts = param_check.load_concepts(None, profiles.active(work))[0]
    for r in rules:
        quote = str((r.get("source") or {}).get("quote") or r.get("quote") or "")
        words = keywords(r)
        if lines and words and not any(k in t for k in words for t in lines):
            out[r["id"]] = "nothing in the target matches its keywords"
        for value in param_check.find_values(quote):
            if param_check.bind(quote, value[0], value[1], concepts) in conflicts:
                out[r["id"]] = "its parameter is in a conflict"
    for g in scanners.groups(rules, [], profiles.active(work)):
        out[g["rule"]] = "it speaks of a group"
    return out


def selected(work, rules):
    """(ids to judge, ids without an importance that are therefore judged)."""
    if of(work) != "quick":
        return {r["id"] for r in rules}, []
    unmarked = [r["id"] for r in rules if not r.get("importance")]
    flagged = signals(work, rules)
    return {r["id"] for r in rules if r.get("importance", "high") == "high" or r["id"] in flagged or r.get("parent")}, unmarked


def page_skip(work, page):
    """Why a page of the visual inventory is not looked at in this depth ('' = look at it)."""
    level = of(work)
    if level == "quick":
        return "depth quick: no visual pass"
    if level == "standard" and page.get("image_count") == 0 and not page.get("drawing"):
        return "depth standard: page without an image or drawing"
    return ""


def summary(work, rules, results):
    """(summary line, errors)."""
    level = of(work)
    if level == "full":
        hand = sorted(i for i, v in results.items() if str(v.get("result", "")).startswith("⏭"))
        return "- Depth: full (nothing left out by depth)", [f"{i}: ⏭️ is only possible at depth quick (fixed at progress.py start)" for i in hand]
    want, unmarked = selected(work, rules)          # standard judges every rule
    out = sorted(r["id"] for r in rules if str((results.get(r["id"]) or {}).get("result", "")).startswith("⏭"))
    errors = [f"{i}: ⏭️ but the depth {level} requires a verdict for it" for i in out if i in want]
    log = progress.load(Path(work) / "progress.json")
    pages = 0
    import checks
    for row in checks.read(Path(work) / "visual_log.json") or []:
        pages += str(row.get("skipped_reason", "")).startswith("depth ")
    blocks = 0
    if level == "quick":
        import graph_checks, graph_store
        folder = graph_store.folder_of(work)
        blocks = len(graph_checks.open_blocks(graph_store.meta(folder))) if folder else 0
    line = (f"- Depth: {level} — left out compared with full: {len(out)} rule(s) not judged{' (' + ', '.join(out[:20]) + (' …' if len(out) > 20 else '') + ')' if out else ''}, "
            f"{pages} visual page(s) not viewed, {blocks} graph section block(s) not read"
            + (f"; {len(unmarked)} rule(s) had no importance and were judged as high" if unmarked else ""))
    return line, errors
