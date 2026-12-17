"""Coverage gates used by matrix.py: every count in the report is computed HERE from the files in the work folder, and verify
recomputes it. A step counts as run when its file exists; files are discovered in the work folder (the folder of rules.json), so a
check cannot be left out by forgetting a flag.
The document graph, the profile choice, document identity, reference coverage, the visual inventory, the parameter check, the self-rule scan, the internal findings and the
self-audit are MANDATORY: without their file, verify fails unless
progress.json records the step as skipped with a reason (shown and counted at the top of the report).

  visual_inventory.json + visual_log.json     visual coverage
  ref_sections.json                           reference coverage
  params.json + param_verdicts.json           parameter conflicts
  doc_identity.json                           documents the user named
  env.json, progress.json                     skipped checks
  profile.json                                the document type(s)
  checks/<step>.json + .verdicts.json         general and profile checks (checks.py)
  internal.json, tbd.json, self_audit.json    judgement checks (judgement.py)
  graph_ref.json -> .rule-check/<doc>/        the document graph (graph_checks.py)
"""
import json, re
from collections import Counter
from pathlib import Path
import visual_inventory, section_inventory, param_check, progress, judgement, prefixes, profiles, id_index, checks, graph_checks, graph_store, depth

ASSUMPTION = "⚑ source assumption"


def cell(s):
    return str(s or "").replace("|", "¦").replace("\n", " ")


def read(work, name):
    p = Path(work) / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def own_violations(work):
    """❌/⚠️ rows of the target's own rules, shaped like the reference rows of the violations table."""
    mine, res = judgement.self_register(work)
    out = []
    for r in mine:
        v = res.get(r["id"]); s = judgement.sym(v)
        if s in ("❌", "⚠️"):
            src = r.get("source") or {}
            out.append((r, v, s, f"target's own rule {r.get('doc_id') or src.get('section', '')} p{src.get('page', '?')}"))
    return out


def tracked_changes(work, rules):
    """(summary lines, skipped entries, errors) from the extraction metadata and <stem>.changes.json next to the extracted text."""
    lines, skipped, errors = [], [], []
    for f in prefixes.texts(work)[0]:
        p = Path(f)
        if p.stem.endswith(".current"):
            continue
        meta_path = p.with_suffix(".json")
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        info = meta.get("tracked_pdf") or {}
        if info.get("status") == "not-run":
            skipped.append((f"tracked-change detection in {p.stem}", info.get("reason", "pdfplumber is not available"), 1))
        changes = p.with_name(f"{p.stem}.changes.json")
        if changes.exists():
            data = json.loads(changes.read_text(encoding="utf-8"))
            n = Counter(c["type"] for c in data["changes"])
            current = p.with_name(f"{p.stem}.current.txt")
            if current.exists():
                line = (f"- Tracked changes detected (izlenen değişiklik algılandı) in {p.stem}: deleted {n['deleted']}, added {n['added']}, "
                        f"possible deletions marked only by colour (kept, check them) {n['suspected']}; rules must be registered from {current.name}")
            else:
                line = (f"- Possible tracked changes in {p.stem}: {n['suspected']} red/grey text run(s) without a strike line; nothing was removed, "
                        f"check them in {changes.name}")
            if data.get("unremoved"):
                line += f"; {len(data['unremoved'])} deletion(s) could NOT be removed from the current text (pages {', '.join(map(str, sorted({u['page'] for u in data['unremoved']})))})"
            lines.append(line)
            if current.exists():
                errors += deleted_quotes(p, current, rules)
        elif meta.get("tracked_changes"):
            lines.append(f"- Tracked changes detected (izlenen değişiklik algılandı) in {p.stem}: {len(meta['tracked_changes'])} DOCX revision(s); the extracted text is the current version")
    return lines, skipped, errors


def deleted_quotes(original, current, rules):
    """A rule quoting text that exists only in the version before the deletions was registered from the wrong text."""
    def flat(path):
        return "".join(re.sub(r"[^\w]", "", l.split("\t", 1)[-1]).lower() for l in path.read_text(encoding="utf-8").splitlines())
    old, new = flat(original), flat(current)
    errors = []
    for r in rules:
        src = r.get("source") or {}
        quote = re.sub(r"[^\w]", "", str(src.get("quote") or r.get("quote") or "")).lower()
        if quote and id_index.doc_stem(str(src.get("doc", ""))) == original.stem and quote in old and quote not in new:
            errors.append(f"{r['id']}: its quote contains text that is deleted (tracked change) in {original.stem}: register it from {current.name}")
    return errors


def collect(work, rules, results, env_path=None, patterns=None, report_text=None):
    """{summary: [lines], sections: [markdown lines], required: [lines that must be in the report], errors: [..], assumed: set(rule ids)}"""
    errors, required, sections, skipped, summary = [], [], [], [], []
    own = judgement.Own(prefixes.load(work)[0])
    facts = [r for r in rules if own.is_fact(r)]
    summary.append(f"- Rules: {len(rules) - len(facts)}; facts: {len(facts)}")
    line, depth_errors = depth.summary(work, rules, results)
    summary.append(line); errors += depth_errors
    state = progress.load(Path(work) / "progress.json")

    line, error = progress.run_summary(state, {**results, **judgement.self_register(work)[1]})
    summary.append(line)
    if error:
        errors.append(error)
    changed_lines, changed_skips, changed_errors = tracked_changes(work, rules)
    summary += changed_lines; skipped += changed_skips; errors += changed_errors

    def missing_gate(step, label, command):
        line, entry, error = judgement.missing_step(state, step, label, command)
        summary.append(line); skipped.append(entry)
        if error:
            errors.append(error)

    chosen = profiles.selection(work)
    if chosen:
        summary.append(f"- Profiles: {', '.join(chosen['profiles'])} ({chosen['source']}) — {cell(chosen['reason'])}")
    else:
        missing_gate("profile", "Profiles", "doc_profile.py")

    ident = read(work, "doc_identity.json")
    assumed = set()
    if ident:
        target = ident["target"]
        for r in rules:
            if id_index.doc_stem(str((r.get("source") or {}).get("doc", ""))) == target:
                assumed.add(r["id"])
        for e in ident["documents"]:
            summary.append(f"- Document identity: {e['note']}")
            if e["status"] == "missing":
                skipped.append((f"checks depending on «{e['name']}»", "document not provided", 1))
        if assumed:
            summary.append(f"- Circular check: {len(assumed)} rule(s)/fact(s) come from the target itself and are marked «{ASSUMPTION}»: {', '.join(sorted(assumed))}")
    else:
        missing_gate("identity", "Document identity", "section_inventory.py identity")

    ref = read(work, "ref_sections.json")
    if ref:
        rows, errs, warns = section_inventory.evaluate(ref, rules, own.p["fact"]); errors += errs
        done = sum(1 for r in rows if r.get("class") in section_inventory.CLASSES)
        summary.append(f"- Reference coverage: {done}/{len(rows)} sections classified; warnings: {len(warns)}")
        sections += ["## Reference coverage", "| Section | Title | Pages | Class | Rules | Facts | Reason |", "|---|---|---|---|---|---|---|"]
        for r in rows:
            pg = f"{r['pages'][0]}-{r['pages'][-1]}" if r["pages"] else r["start"]
            sections.append(f"| {cell(r['id'])} | {cell(('[appendix: numbering restarts] ' if r.get('kind') == 'appendix' and r.get('annex') else '') + r['title'])} | {pg} | {r.get('class') or '**UNCLASSIFIED**'} | {len(r['rules'])} | {len(r['facts'])} | {cell(r.get('reason'))} |")
            required.append(f"| {cell(r['id'])} |")
        if warns:
            sections += ["", "Warnings (descriptive-only sections with values or obligation words; re-check them):"] + [f"- {w}" for w in warns]
            required += [f"- {w}" for w in warns]
        sections.append("")
    else:
        missing_gate("reference", "Reference coverage", "section_inventory.py scan")

    inv = read(work, "visual_inventory.json")
    if inv:
        checked, skip, missing, errs = visual_inventory.evaluate(inv, read(work, "visual_log.json"))
        errors += errs
        if missing:
            errors.append(f"visual pass incomplete, {len(missing)} inventory page(s) neither checked nor skipped with a reason: {', '.join(missing[:30])}")
        line = f"Visual coverage: {len(checked)}/{len(inv['pages'])} pages"
        summary.append(f"- {line}; skipped with reason: {len(skip)}; open: {len(missing)}")
        for reason, n in sorted(Counter(r for _, r in skip).items()):
            skipped.append(("visual pages", reason, n))
        calls = {(r.get("doc"), r.get("method")) for r in read(work, "visual_log.json") or [] if r.get("checked") is True}
        total = sum(d.get("pages_total", 0) for d in inv["documents"])
        text_only = sum(len(d.get("text_only_pages", [])) for d in inv["documents"])
        summary.append(f"- Pages: {total} in the document(s); opened as images: {len(checked)} (in {len(calls)} Read call(s)); "
                       f"in the visual inventory but not opened: {len(inv['pages']) - len(checked)}; never opened, text only: {text_only}; "
                       f"other pages with nothing to look at: {total - len(inv['pages']) - text_only}")
        for d in inv["documents"]:
            if d.get("text_only_pages"):
                summary.append(f"- Text-only pages of {d['file']}: {len(d['text_only_pages'])}, not opened as images, checked from the text layer")
            if not d.get("images_detected", True):
                skipped.append((f"image and drawing detection in {d['file']}", "pypdf not available; the visual inventory is incomplete", d["pages_total"]))
            if d["decorative_only_pages"]:
                skipped.append((f"visual pages of {d['file']}", "only graphic is an image repeated on most pages (treated as decoration)", len(d["decorative_only_pages"])))
        log = read(work, "visual_log.json") or []
        sections += ["## Visual coverage", line,
                     "Skipped pages: " + ("; ".join(f"{n} ({r})" for n, r in skip) or "none"),
                     "Open pages: " + (", ".join(missing) or "none")]
        for d in inv["documents"]:
            if d.get("text_only_pages"):
                sections.append(f"- {d['doc']}: text-only pages, NOT opened as images: {visual_inventory.ranges(d['text_only_pages'])}. "
                                "Reason: a full text layer and no image, drawing or table found on the page; checked from the extracted text only.")
        sections += [f"- WARNING: {w}" for w in inv["warnings"]]
        for d in inv["documents"]:
            if d["decorative_only_pages"]:
                sections.append(f"- {d['doc']}: pages whose only graphic is a repeated (decorative) image, not in the inventory: {d['decorative_only_pages']}")
        sections += ["", "| Document | Page | Type | IDs | Checked | Findings / skip reason |", "|---|---|---|---|---|---|"]
        docs = [d["doc"] for d in inv["documents"]]
        by = {visual_inventory.key(r, docs): r for r in log if "page" in r}
        for p in inv["pages"]:
            r = by.get((p["doc"], p["page"]), {})
            sections.append(f"| {p['doc']} | {p['page']} | {p['type']} | {cell(' '.join(p['ids']))} | {'yes' if r.get('checked') is True else 'no'} | {cell(r.get('findings') or r.get('skipped_reason'))} |")
        sections.append("")
        required += [line] + ([f"{n} ({r})" for n, r in skip])
    else:
        missing_gate("visual", "Visual coverage", "visual_inventory.py scan")

    params = read(work, "params.json")
    if params:
        rows, errs = param_check.evaluate(params, read(work, "param_verdicts.json")); errors += errs
        judged = sum(1 for r in rows if r["verdict"])
        real = sum(1 for r in rows if r["verdict"] == "real")
        summary.append(f"- Parameter conflicts: {len(rows)} (judged {judged}, real {real}); values without a concept: {params['unassigned']}")
        if params.get("added_concepts"):
            summary.append(f"- Document-specific parameter concepts added in this run (param_concepts.local.json): {', '.join(params['added_concepts'])}")
        sections += ["## Parameter conflicts (internal-consistency candidates)", "| Conflict | Kind | Target | Reference | Model | Verdict | Note |", "|---|---|---|---|---|---|---|"]
        for r in rows:
            sections.append(f"| {r['id']} | {', '.join(r['kinds'])} | {', '.join(r['target_values'])} | {', '.join(r['reference_values'])} | {', '.join(r['model_values'])} | {r['verdict'] or '**NO VERDICT**'} | {cell(r['note'])} |")
            required.append(f"| {r['id']} |")
        sections += [f"- {n}" for n in params["notes"]] + [""]
    else:
        missing_gate("params", "Parameter conflicts", "param_check.py scan")

    graph = graph_checks.evaluate(work, {**results, **judgement.self_register(work)[1]})
    if graph:
        summary += graph["summary"]; sections += graph["sections"]; errors += graph["errors"]
    else:
        missing_gate("graph", "Document graph", "graph.py build, blocks, check")

    own_res = judgement.self_register(work)[1]
    checked = checks.evaluate(work, rules, {**results, **own_res}, own)
    errors += checked["errors"]; sections += checked["sections"]; skipped += checked["skipped"]; summary += checked["summary"]
    judged = judgement.collect(work, rules, results, patterns, report_text, checked)
    errors += judged["errors"]; sections += judged["sections"]; skipped += judged["skipped"]

    env = json.loads(Path(env_path).read_text(encoding="utf-8")) if env_path else read(work, "env.json")
    if env:
        skipped += [("environment", u, 1) for u in env.get("unavailable_checks", [])]
    listed = {k for k, label in (("profile", "profile.json"), ("identity", "doc_identity.json"), ("reference", "ref_sections.json"), ("visual", "visual_inventory.json"),
                                 ("params", "params.json"), ("self-rules", "self_sections.json"), ("internal", "internal.json"), ("graph", graph_store.POINTER))
              if not (Path(work) / label).exists()} | {"self-audit"} | {c[0] for c in checks.catalogue(work)}          # already counted above
    skipped += [(f"step {k}", v["reason"], 1) for k, v in state["steps"].items() if v["state"] == "skipped" and k not in listed]
    summary.append(f"- Skipped checks: {sum(n for *_, n in skipped)}")
    summary += [f"  - {what}: {reason} ({n})" for what, reason, n in skipped]
    summary += judged["summary"]
    required = summary + required + checked["required"] + judged["required"]
    required += [f"| {n} | {root['label']} |" for n, root in enumerate(judged["roots"], 1)]       # the numbered violations line
    return {"summary": summary, "sections": sections, "required": required, "errors": errors, "assumed": assumed,
            "roots": judged["roots"], "warnings": judged["warnings"], "check_rows": checked["violations"]}
