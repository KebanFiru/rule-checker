#!/usr/bin/env python3
"""General checks (every document) and the extra checks of the selected profiles (standard library only). Every one is a mandatory
step: a script finds candidates, the model judges each of them, matrix.py verify requires it or a recorded skip with a reason.

  checks.py list [--work work]                          the checks of this run and their step names
  checks.py scan all|<step>[,<step>] --target work/ex/target.txt [--ref work/ex/ref.txt …] [--rules work/rules.json]
                 [--model process_model.yaml] [--work work]                     -> work/checks/<step>.json
  checks.py verdict <step> part.json [--work work]      part: {"<item id>": {"verdict": "…", …},
                                                                "+1": {"loc": "p3:L4", "quote": "…target text…", "verdict": "…"},   an item you add
                                                                "_review": {"note": "what was looked at"}}
  checks.py status [--work work]                        what is still open, with the verdicts each check accepts

A candidate a script can decide by itself carries «auto» (closers.py): verdict ok-auto, never accepted from a part; judging it anyway overrides it.
In groups the key «group:<wording>» gives one verdict to every open item with that wording.
Step names: groups lists values reverse terms vague outcomes examples, and profile:<check> for the checks of the selected profile(s).
Verdicts: terms, vague, examples and the profile checks take ok | finding | tbd | not-applicable; groups, lists, values, reverse and
outcomes take their own (below) plus finding | tbd. "note" says why (not needed for a finding).
  finding        "issue", "fix" (when "result" is ❌, the default), "result" ❌|⚠️, optional "severity", "target_loc"; becomes a row of
                 the violations table. "row": "R-012" instead binds it to an existing ❌/⚠️ row.
  tbd            the note cites TBD-n (tbd.json)
Quotes are looked up in the cited text; one that is not there is rejected.
  groups    expanded {"members": [..]} (each needs a register row with "parent": <rule>, "member": <name>) | unknown (members not found:
            the rule's row is ❓ or ❌) | not-group
  lists     compared {"ref_items", "target": {"loc": "p2:L5", "items": [..]}, "aliases": {ref: target}}; with a difference also
            "result"/"issue"/"fix", or "accepted": "why the difference is allowed" | no-target-list | not-a-set
  values    justified {"quote": the target's reason/assumption/source} | sourced {"ref_loc", "quote": reference text} |
            unsourced (a finding) | not-a-value
  reverse   grounded {"ref_loc", "quote": reference text} | internal {"quote": target text} | unsupported | assumption (TBD-n) |
            not-attribution
  outcomes  covered {"quote": the target step that produces it} | not-an-outcome
"""
import argparse, hashlib, json, os, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from id_index import parse_lines, doc_stem
import graph_checks, list_compare, prefixes, profiles, progress, scanners

GENERAL = [("groups", "Group wording expanded per member"), ("lists", "Lists complete"), ("values", "Values without a source"),
           ("reverse", "Reverse traceability"), ("terms", "Terms and format consistency"), ("vague", "Vague or unverifiable wording"),
           ("outcomes", "Outputs and record changes have a step"), ("examples", "Example data consistent")]
COMMON = ("ok", "finding", "tbd", "not-applicable")
OWN_VERDICTS = {"groups": ("expanded", "unknown", "not-group"), "lists": ("compared", "no-target-list", "not-a-set"),
                "values": ("justified", "sourced", "unsourced", "not-a-value"), "reverse": ("grounded", "internal", "unsupported", "assumption", "not-attribution"),
                "outcomes": ("covered", "not-an-outcome")}
NEEDS_REVIEW = ("outcomes", "examples")          # a script finds little here: without items the model says what it looked at
DEFAULT_ISSUE = {"unsupported": "dayanaksız atıf / attribution with no counterpart in the reference",
                 "unsourced": "kaynaksız değer / value with no counterpart in the reference and no stated reason"}
FINDINGS = ("finding", "unsupported", "unsourced")
OPEN = ("tbd", "assumption", "unknown")          # settle nothing: re-read every time in the self-audit


def catalogue(work):
    """[(step, title, scanner spec or None, needs a review note when it has no item)]."""
    out = [(k, t, None, k in NEEDS_REVIEW) for k, t in GENERAL]
    if profiles.selection(work):
        out += [(f"profile:{c['name']}", c["title"], c, bool(c.get("review"))) for c in profiles.active(work)["checks"]]
    return out


def path_of(work, step, verdicts=False):
    return Path(work) / "checks" / (step.replace(":", "-") + (".verdicts.json" if verdicts else ".json"))


AUTO = "ok-auto"          # given only by closers.py, never accepted from a part


def closures(work, step, spec, items, src, rules):
    """{item id: evidence} of the candidates that close by themselves; computed from the texts every time."""
    import closers
    if not items:
        return {}
    ctx = closers.context(src.files["target"], src.files["ref"], rules)
    return {x["id"]: why for x in items if (why := closers.closure(step, spec, x, ctx))}


def read(path, default=None):
    p = Path(path)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def verdicts_allowed(step):
    own = OWN_VERDICTS.get(step, ())
    return tuple(own) + (("finding", "tbd") if step in OWN_VERDICTS else COMMON)


def item_id(step, key):
    return f"{step.split(':')[-1]}:{hashlib.sha256(key.encode('utf-8')).hexdigest()[:8]}"


def flat(s):
    return "".join(re.findall(r"\w+", str(s).replace("İ", "i").lower()))


class Sources:
    """The extracted text the verdicts quote from."""

    def __init__(self, work, inputs):
        self.files = {role: [str((Path(work) / f)) for f in inputs.get(role, [])] for role in ("target", "ref")}

    def has(self, role, quote, loc=None, window=60):
        want = flat(quote)
        if not want:
            return False
        for f in self.files[role]:
            if not Path(f).exists():
                continue
            rows = list(parse_lines(f))
            if loc:
                doc, _, at = str(loc).rpartition(" ")
                at = re.sub(r"^(p\d+:L\d+)-\d+$", r"\1", at)          # a joined item of the compact view: its first line
                if doc and doc != doc_stem(f):
                    continue
                i = next((i for i, (l, _) in enumerate(rows) if l == at), None)
                if i is None:
                    continue
                rows = rows[i:i + window]
            if want in flat(" ".join(t for _, t in rows)):
                return True
        return False


# ---------- scan ----------
def run_scanner(step, spec, target, refs, rules, work, model):
    data = profiles.active(work)
    note = ""
    if step == "groups":
        found = scanners.groups(rules, target, data)
    elif step == "lists":
        found = scanners.lists(refs)
    elif step == "values":
        found = scanners.values(target, refs)
    elif step == "reverse":
        found = scanners.reverse(target, refs, data)
    elif step == "terms":
        found = scanners.terms(target)
    elif step == "vague":
        found = scanners.vague(target, data, Path(work) / "vague_terms.local.json")
    elif step == "outcomes":
        found, note = scanners.outcomes(target, model)
    elif step == "examples":
        found = scanners.examples(target)
    else:
        found = scanners.PROFILE_SCANNERS[spec["scanner"]](target, spec)
    found = graph_checks.hints(step, found, work, rules, scanners.item)
    items, seen = [], set()
    for x in found:
        x["id"] = item_id(step, x.pop("key"))
        if x["id"] not in seen:
            seen.add(x["id"]); items.append(x)
    return items, note


def cmd_scan(a):
    import param_check
    work = Path(a.work)
    data = profiles.active(work)
    param_check.use_units(data["units"] + [{"dimension": "count", **u} for u in scanners.lexicon()["count_units"]])
    todo = catalogue(work)
    if a.steps != "all":
        want = a.steps.split(",")
        unknown = sorted(set(want) - {c[0] for c in todo})
        if unknown:
            sys.exit(f"unknown check(s) {unknown}; this run has: {', '.join(c[0] for c in todo)}")
        todo = [c for c in todo if c[0] in want]
    rules = read(a.rules or work / "rules.json", [])
    rules = rules["rules"] if isinstance(rules, dict) else rules
    model = a.model or scanners.model_file(work)
    rel = lambda fs: [os.path.relpath(Path(f).resolve(), work.resolve()) for f in fs]
    skipped = progress.load(work / "progress.json")["steps"]
    for step, title, spec, _ in todo:
        if (skipped.get(step) or {}).get("state") == "skipped" and a.steps == "all":
            continue
        items, note = run_scanner(step, spec, a.target, a.ref or [], rules, work, model)
        auto = closures(work, step, spec, items, Sources(work, {"target": rel(a.target), "ref": rel(a.ref or [])}), rules)
        for x in items:
            if x["id"] in auto:
                x["auto"] = auto[x["id"]]
        out = path_of(work, step); out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"check": step, "title": title, "note": note, "inputs": {"target": rel(a.target), "ref": rel(a.ref or [])},
                                   "model": str(model) if model and step == "outcomes" else "", "items": items}, ensure_ascii=False, indent=1), encoding="utf-8")
        have = read(path_of(work, step, True), {})
        todo_ = [i for i in items if i["id"] not in have and not i.get("auto")]
        print(f"{step}: {len(items)} candidate(s), {len(auto)} closed by the script, {len(todo_)} to judge" + (f" — {note}" if note else ""))
        for x in todo_[:a.show]:
            print(f"  {x['id']} {x['loc']}: {x['text'][:150]}" + (f"  [{x['why']}]" if x.get("why") else "")
                  + (f"  items: {x['ref_items']}" if x.get("ref_items") else ""))
        if len(todo_) > a.show:
            print(f"  … {len(todo_) - a.show} more in {out}")
    print("Judge every candidate: checks.py verdict <step> part.json (verdicts: checks.py status)")


# ---------- judging ----------
def problems(step, item, v, src, own):
    """What is wrong with one verdict (None if nothing)."""
    kind = v.get("verdict")
    if kind not in verdicts_allowed(step):
        return f"verdict must be one of {', '.join(verdicts_allowed(step))}"
    note = str(v.get("note", "")).strip()
    if kind in FINDINGS:
        if v.get("row"):
            return None
        result = v.get("result", "❌").replace("️", "")
        if result not in ("❌", "⚠"):
            return "result must be ❌ or ⚠️"
        if not str(v.get("issue", "")).strip() and kind not in DEFAULT_ISSUE:
            return "a finding needs an issue"
        if result == "❌" and not str(v.get("fix", "")).strip():
            return "a ❌ finding needs a fix"
        return None
    if kind in ("tbd", "assumption"):
        return None if own.tbd_ref.search(note) else f"the note cites the open decision as {own.p['tbd']}-n (tbd.json)"
    if kind == "compared":
        return list_problem(item, v, src)
    if kind == "expanded":
        return None if v.get("members") else "list the members"
    if kind in ("justified", "internal", "covered"):
        return None if src.has("target", v.get("quote", "")) else "the quote does not occur in the target text"
    if kind in ("sourced", "grounded"):
        if not str(v.get("ref_loc", "")).strip():
            return "give ref_loc"
        return None if src.has("ref", v.get("quote", "")) else "the quote does not occur in the reference text"
    return None if note else "give a note: why"


def list_problem(item, v, src):
    ref_items = v.get("ref_items") or item.get("ref_items") or []
    target = v.get("target") or {}
    if len(ref_items) < 2:
        return "give ref_items (the set the reference enumerates)"
    if not isinstance(target.get("items"), list) or not target.get("loc"):
        return 'give target: {"loc": "p2:L5", "items": [...]}'
    gone = [x for x in ref_items if not src.has("ref", x, item.get("loc") if not v.get("ref_items") else v.get("ref_loc"), 80)]
    if gone:
        return f"not at the cited place of the reference: {gone}"
    gone = [x for x in target["items"] if not src.has("target", x, target["loc"])]
    if gone:
        return f"not at {target['loc']} of the target: {gone}"
    r = list_compare.compare(ref_items, target["items"], v.get("aliases"))
    if (r["missing"] or r["extra"]) and not str(v.get("accepted", "")).strip():
        result = v.get("result", "").replace("️", "")
        if not v.get("row") and (result not in ("❌", "⚠") or not str(v.get("issue", "")).strip() or result == "❌" and not str(v.get("fix", "")).strip()):
            return f"{list_compare.line(r)}: give result, issue and fix (or row), or accepted: why the difference is allowed"
    return None


def violation(step, item, v):
    """The violation row a verdict creates, or None."""
    kind = v.get("verdict")
    if v.get("row"):
        return None
    result = str(v.get("result", "")).replace("️", "")
    issue = str(v.get("issue", "")).strip() or DEFAULT_ISSUE.get(kind, "")
    if kind == "compared":
        r = list_compare.compare(v.get("ref_items") or item.get("ref_items"), v["target"]["items"], v.get("aliases"))
        if str(v.get("accepted", "")).strip() or not (r["missing"] or r["extra"]):
            return None
        evidence = list_compare.line(r, v.get("aliases"))
        loc = v["target"]["loc"]
    elif kind in FINDINGS:
        result = result or "❌"
        evidence, loc = item["text"], item["loc"]
    else:
        return None
    return {"result": "⚠️" if result == "⚠" else result, "evidence": evidence, "issue": issue, "fix": str(v.get("fix", "")),
            "severity": str(v.get("severity", "")), "target_loc": str(v.get("target_loc") or loc)}


def cmd_verdict(a):
    work = Path(a.work)
    data = read(path_of(work, a.step))
    if data is None:
        sys.exit(f"{a.step}: not scanned yet (checks.py scan {a.step} …)")
    own = own_ids(work)
    src = Sources(work, data["inputs"])
    items = {i["id"]: i for i in data["items"]}
    vpath = path_of(work, a.step, True)
    have = read(vpath, {})
    bad, done = [], []
    part = json.loads(Path(a.part).read_text(encoding="utf-8"))
    if a.step == "groups":          # «group:<wording>» is one judgement for every rule that uses that wording
        for key in [k for k in part if k.startswith("group:")]:
            v = part.pop(key)
            same = [i for i, x in items.items() if fold_group(x) == key[6:].strip().lower() and i not in have and not x.get("auto")]
            part.update({i: v for i in same})
            if not same:
                bad.append(f"{key}: no open item with this wording")
    for key, v in part.items():
        if key == "_review":
            if not str(v.get("note", "")).strip():
                bad.append("_review: give a note (what was looked at)"); continue
        elif key.startswith("+"):
            if not src.has("target", v.get("quote", "")):
                bad.append(f"{key}: an added item needs a quote that occurs in the target text"); continue
            item = {"id": item_id(a.step, "add|" + v["quote"]), "loc": str(v.get("loc", "-")), "text": " ".join(v["quote"].split())[:220], "added": True,
                    "ref_items": v.get("ref_items")}
            why = problems(a.step, item, v, src, own)
            if why:
                bad.append(f"{key}: {why}"); continue
            have[item["id"]] = {**v, "item": item}; done.append(item["id"]); continue
        else:
            item = items.get(key) or (have.get(key) or {}).get("item")
            if item is None:
                bad.append(f"{key}: no such item"); continue
            why = problems(a.step, item, v, src, own)
            if why:
                bad.append(f"{key}: {why}"); continue
            if item.get("added"):
                v = {**v, "item": item}
        have[key] = v; done.append(key)
    vpath.write_text(json.dumps(have, ensure_ascii=False, indent=1), encoding="utf-8")
    progress.checkpoint(work, "checks", [f"{a.step} {k}" for k in done])
    print(f"{len(done)} recorded; still open: {sum(1 for i, x in items.items() if i not in have and not x.get('auto'))}")
    if bad:
        print("REJECTED:\n  " + "\n  ".join(bad)); sys.exit(1)


def fold_group(item):
    return " ".join(str(item.get("group", "")).replace("İ", "i").lower().split())


def own_ids(work):
    import judgement
    return judgement.Own(prefixes.load(work)[0])


# ---------- gate ----------
def cell(s):
    return str(s or "").replace("|", "¦").replace("\n", " ")


def evaluate(work, rules, results, own):
    """{summary, sections, required, errors, skipped, violations: [(row id, result dict, source label)], notes: [texts to check for references]}"""
    work = Path(work)
    state = progress.load(work / "progress.json")
    out = {"summary": [], "sections": [], "required": [], "errors": [], "skipped": [], "violations": [], "notes": [],
           "audit": [], "open": []}          # audit: [(row for the self-audit, its result)]; open: what has to be judged before it
    table = []
    by = {r["id"]: r for r in rules}
    number = 0
    for step, title, spec, needs_review in catalogue(work):
        label = f"Check {step} ({title})"
        recorded = state["steps"].get(step) or {}
        reason = str(recorded.get("reason", "")).strip() if recorded.get("state") == "skipped" else ""
        data, have = read(path_of(work, step)), read(path_of(work, step, True), {})
        if reason:
            out["summary"].append(f"- {label}: SKIPPED ({reason})"); out["skipped"].append((f"check {step}", reason, 1))
            continue
        if data is None:
            out["open"].append(f"{step} (not scanned)")
            out["summary"].append(f"- {label}: NOT RUN (checks.py scan {step})"); out["skipped"].append((f"check {step}", "not run", 1))
            out["errors"].append(f"check {step} not run: checks.py scan {step} …, or record why not: progress.py step work/progress.json {step} skipped --reason \"…\"")
            continue
        src = Sources(work, data["inputs"])
        items = list(data["items"])
        known = {i["id"] for i in items}
        items += [v["item"] for k, v in have.items() if k != "_review" and k not in known and v.get("item")]
        if step == "groups":          # the register may have grown since the scan
            for g in scanners.groups(rules, src.files["target"], profiles.active(work)):
                g["id"] = item_id(step, g.pop("key"))
                if g["id"] not in {i["id"] for i in items}:
                    items.append(g)
        tally, open_ = {}, []
        auto = closures(work, step, spec, [x for x in items if x["id"] not in have], src, rules)
        for x in items:
            v = have.get(x["id"]) or ({"verdict": AUTO, "note": auto[x["id"]]} if x["id"] in auto else None)
            if v is None:
                open_.append(x["id"]); tally["open"] = tally.get("open", 0) + 1
                out["open"].append(x["id"])
                table.append(f"| {x['id']} | {step} | {cell(x['loc'])} | {cell(x['text'])} | **NOT JUDGED** | |")
                continue
            why = None if x["id"] not in have else problems(step, x, v, src, own)
            if why:
                out["errors"].append(f"{x['id']}: {why}")
            kind = v.get("verdict", "?")
            extra = []
            if kind == "compared" and not why:
                extra.append(list_compare.line(list_compare.compare(v.get("ref_items") or x.get("ref_items"), v["target"]["items"], v.get("aliases")), v.get("aliases")))
                extra += [f"accepted: {v['accepted']}"] if v.get("accepted") else []
            if step == "groups" and not why:
                extra += group_errors(x, v, by, results, src, out["errors"])
            if v.get("row"):
                target = results.get(v["row"]) or {}
                if str(target.get("result", "")).replace("️", "") not in ("❌", "⚠"):
                    out["errors"].append(f"{x['id']}: row {v['row']} is not a ❌/⚠️ row")
                extra.append(f"see {v['row']}")
            row = None if why else violation(step, x, v)
            if row:
                number += 1
                rid = f"{own.p['check']}-{number}"
                out["violations"].append((rid, row, f"check {step}"))
                extra.append(f"→ {rid}")
            if not why and not v.get("row"):          # a verdict bound to a row is re-read with that row
                result = row["result"] if row else "⚖️" if kind in ("tbd", "assumption") else "❓" if kind == "unknown" else "✅"
                out["audit"].append(({"id": x["id"], "pool": "checks", "label": rid if row else step, "source": {"doc": step, "page": x["loc"]}},
                                     {"result": result, "always": kind in OPEN, "evidence": x["text"], "verdict": v}))
            shown = "❓ unknown" if kind == "unknown" else kind
            tally[shown] = tally.get(shown, 0) + 1
            note = "; ".join([str(v.get(k)) for k in ("note", "issue", "quote") if v.get(k)] + extra)
            out["notes"].append((f"check {step} {x['id']}", f"{note} {v.get('fix', '')}"))
            table.append(f"| {x['id']} | {step} | {cell(x['loc'])} | {cell(x['text'])} | {shown} | {cell(note)} |")
        if open_:
            out["errors"].append(f"check {step}: {len(open_)} candidate(s) not judged: {', '.join(open_[:8])}")
        stale = [k for k, v in have.items() if k != "_review" and k not in {i["id"] for i in items}]
        if stale:
            out["errors"].append(f"check {step}: verdict(s) for items that no longer exist after a re-scan: {', '.join(stale[:8])} (remove them from {path_of(work, step, True).name})")
        review = str((have.get("_review") or {}).get("note", "")).strip()
        if needs_review and not items and not review:
            out["errors"].append(f"check {step}: no item; record what was looked at ({{\"_review\": {{\"note\": \"…\"}}}}), add items, or skip it with a reason")
        found = sum(1 for _, _, s in out["violations"] if s == f"check {step}")
        counts = ", ".join(f"{k} {n}" for k, n in sorted(tally.items())) or "no item"
        out["summary"].append(f"- {label}: {len(items)} item(s): {counts}; violation rows {found}" + (f"; reviewed: {review}" if review else "")
                              + (f"; {data['note']}" if data.get("note") else ""))
    verdicts = read(work / "param_verdicts.json", {})
    for c in (read(work / "params.json") or {}).get("conflicts", []):
        v = verdicts.get(c["id"]) or {}
        if v.get("verdict") == "false-positive":          # a dismissed parameter conflict is sampled with the dismissed check items
            out["audit"].append(({"id": c["id"], "pool": "checks", "label": "params", "source": {"doc": "params", "page": c["places"][0] if c.get("places") else ""}},
                                 {"result": "✅", "evidence": "; ".join(c.get("places", [])), "verdict": v}))
    if table:
        auto_n = sum(1 for r in table if f"| {AUTO} |" in r)
        open_n = sum(1 for r in table if "**NOT JUDGED**" in r)
        out["summary"].append(f"- Check candidates: {len(table)}; closed by the script ({AUTO}, evidence in the Checks table, sampled by the self-audit): {auto_n}; judged one by one or by wording: {len(table) - auto_n - open_n}")
        out["sections"] += ["## Checks (general and profile)", "| Item | Check | Location | Text | Verdict | Note |", "|---|---|---|---|---|---|", *table, ""]
        out["required"] += table
    return out


def group_errors(item, v, by, results, src, errors):
    rid = item.get("rule")
    parent = str((results.get(rid) or {}).get("result", "")).replace("️", "")
    if v["verdict"] == "unknown" and parent not in ("❓", "❌"):
        errors.append(f"{rid}: the members of «{item.get('group')}» are unknown, so its row is ❓ (or ❌), not {parent or 'empty'}")
    if v["verdict"] != "expanded":
        return []
    subs = {str(r.get("member", "")).lower(): r["id"] for r in by.values() if r.get("parent") == rid}
    out = []
    for m in v["members"]:
        if not src.has("target", m):
            errors.append(f"{rid}: member «{m}» does not occur in the target")
        if m.lower() not in subs:
            errors.append(f"{rid}: no sub-rule for member «{m}»: add a register row with \"parent\": \"{rid}\", \"member\": \"{m}\"")
        else:
            out.append(f"{m}: {subs[m.lower()]}")
    bad = [s for s in subs.values() if str((results.get(s) or {}).get("result", "")).replace("️", "") in ("❌", "⚠", "❓")]
    if parent == "✅" and bad:
        errors.append(f"{rid}: ✅ although its sub-rule(s) {', '.join(bad)} are not")
    return out


def skip_conflicts(work, rules):
    """{step: [items that need it]} for checks that have something to judge."""
    work = Path(work)
    need = {}
    for step, *_ in catalogue(work):
        data, have = read(path_of(work, step)), read(path_of(work, step, True), {})
        waiting = [f"{k} (has a verdict)" for k in have if k != "_review"]
        if step == "outcomes":          # a document that describes no process may skip it, one with a process model may not
            model = scanners.model_file(work) or (data or {}).get("model")
            waiting += [f"{model} (process model)"] if model else []
        else:
            waiting += [f"{i['id']} (candidate)" for i in (data or {}).get("items", [])]
        if step == "groups":          # the register itself needs the step, scanned or not
            waiting += [f"{r['id']} (sub-rule of {r['parent']})" for r in rules if r.get("parent")]
            waiting += [f"{g['rule']} (its rule speaks of «{g['group']}»)" for g in scanners.groups(rules, [], profiles.active(work))]
        need[step] = waiting
    return need


def cmd_list(a):
    for step, title, spec, _ in catalogue(a.work):
        print(f"{step:<34} {title}" + (f"  [profile {spec['profile']}]" if spec else ""))


def cmd_status(a):
    for step, title, spec, needs_review in catalogue(a.work):
        data, have = read(path_of(a.work, step)), read(path_of(a.work, step, True), {})
        recorded = progress.load(Path(a.work) / "progress.json")["steps"].get(step) or {}
        if recorded.get("state") == "skipped":
            print(f"{step}: skipped ({recorded['reason']})")
        elif data is None:
            print(f"{step}: not scanned")
        else:
            todo = [i["id"] for i in data["items"] if i["id"] not in have and not i.get("auto")]
            review = needs_review and not data["items"] and "_review" not in have
            print(f"{step}: {len(data['items'])} item(s), open {len(todo)}" + (", needs a _review note" if review else "")
                  + (f": {', '.join(todo[:10])}" if todo else "") + (f"  [verdicts: {', '.join(verdicts_allowed(step))}]" if todo or review else ""))


def main():
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("list"); p.add_argument("--work", default="work"); p.set_defaults(f=cmd_list)
    p = sp.add_parser("scan"); p.add_argument("steps"); p.add_argument("--target", nargs="+", required=True); p.add_argument("--ref", nargs="*"); p.add_argument("--rules")
    p.add_argument("--model"); p.add_argument("--work", default="work"); p.add_argument("--show", type=int, default=15); p.set_defaults(f=cmd_scan)
    p = sp.add_parser("verdict"); p.add_argument("step"); p.add_argument("part"); p.add_argument("--work", default="work"); p.set_defaults(f=cmd_verdict)
    p = sp.add_parser("status"); p.add_argument("--work", default="work"); p.set_defaults(f=cmd_status)
    a = ap.parse_args(); a.f(a)


if __name__ == "__main__":
    import output
    output.run(main)
