#!/usr/bin/env python3
"""The whole document workflow in four commands. Every output ends with what to do next and already holds the text to judge, so one
tool call carries one block of work.

  rc.py prep TARGET --ref REF [REF …] [--review R …] [--names "Annex B" … | --no-names] [--profile p] [--fresh] [--depth quick|standard|full]
             [--docx-source target.docx] [--from .rule-check/<earlier doc>]
  rc.py candidates [--block N] [--size 50]      the next work (again): document block, rule block, checks, visual pages or self-audit
  rc.py record part.json | -                    record a part (- reads standard input), run the gates for it, print the next work
  rc.py finish [--title "…"]                    coverage, report, verify, deliverables in work/deliver/
  rc.py read FILE [--pages 3-5]                 read extracted text through the counter

Part: one JSON object; every key is optional.
  block        id printed with a document block (marks it read)
  classes      {section id: {"class": "rule-bearing|fact|open-question|descriptive-only", "reason": "…"}}
  rules        [{"id","source":{"doc","page","section","quote"},"type","keywords":[…],"importance","parent","member","kind":"fact"}]
  graph        {"nodes":[{"id","type","label","attrs","src":{"doc","loc","quote"}}],"edges":[{"from","to","type","attrs","src"}]}
  results / self_results   {id: {"result","evidence","target_loc","issue","fix","severity","members"}}
  checks       {step: {item id | "+1" | "_review": {"verdict","note",…}}}
  params       {conflict id: {"verdict","note"}}
  self_classes {candidate id: {"class","reason"}}     self_rules  [rows]
  internal     [{"id":"IF-1","text",…,"rules":[…]}]   internal_md "text"      tbd [{"id","text"}]
  visual       [{"page","checked","method":"Read pages 3-9","findings","skipped_reason"}]
  per_person   "markdown": the verdicts on the review comments
  audit        {row id: {"source":"what was re-read","note"}}
  gaps         {gap: reason}                          skip {step: reason}
Definitions of results and check verdicts: rc.py record --help-verdicts
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import checks, depth, id_index, output, param_check, plan_reads, prefixes, profiles, progress, section_inventory
from id_index import parse_lines, doc_stem
from matrix import load_rules

BUDGET = 24000          # characters one output may carry: more would be cut off by the tool
# what a run judged: a NEW run must not take these over, or their rules would never be judged again (the graph stays: update mode)
JUDGED = ("results.json", "self_results.json", "rules.json", "self_rules.json", "ref_sections.json", "self_sections.json", "doc_identity.json",
          "param_verdicts.json", "internal.json", "internal.md", "tbd.json", "visual_log.json", "self_audit.json", "checks", "read_plan.json",
          "report.md", "rc_state.json", "per_person.md")
REVIEW_ASK = """per_person (markdown, nothing else in it): «## <person>» then «n. [Valid|Partially valid|Invalid|Team decision needed|Already fixed|Touches an
immutable document] rationale (rule ID / place). Suggestion: …», one item per comment. Conflicting suggestions of two people: merge, propose a middle path,
do NOT decide, ask."""
WORK = Path("work")
VERDICTS = """RESULT of a rule or fact: ✅ compliant | ❌ violation (needs "fix") | ⚠️ partial | ➖ not applicable (never for a missing thing) |
❓ cannot verify | ⚖️ reference contradiction / team decision (cites TBD-n, defined in tbd). Evidence cites a place (page/line/ID) of THIS rule.
A missing item gets its own row; a row "section X is missing" lists them in "members". A contradiction inside the target is an IF-n in
"internal", bound to the rules it concerns, and named on their rows.
CHECK verdicts: terms, vague, examples, profile checks: ok | finding | tbd | not-applicable. A finding needs "issue" (and "fix" if ❌).
groups: expanded + "members" (add one rule per member with "parent","member") | unknown | not-group.  lists: compared ("target":{"loc","items"})
| no-target-list | not-a-set.  values: justified | sourced ("ref_loc","quote") | unsourced | not-a-value.  reverse: grounded
("ref_loc","quote") | internal | unsupported | assumption | not-attribution.  outcomes: covered | finding | not-an-outcome. All also: tbd.
An item the scripts missed: "+1": {"loc","quote","verdict",…}. Nothing to judge but a review is needed: "_review": {"note"}.
PARAMETER conflict: real | not-a-conflict, with a note."""


# what each general check asks (profile checks: the profile file); printed only for the checks that have something to judge
ASK = {"groups": "a rule about every/all X: expanded + members (then one rule per member with parent, member) | unknown | not-group",
       "lists": "the reference enumerates a set: compared (target {loc, items}; a difference needs result/issue/fix or accepted) | no-target-list | not-a-set",
       "values": "a target number with no counterpart: justified (quote) | sourced (ref_loc, quote) | unsourced (a finding with fix) | not-a-value",
       "reverse": "the target cites the reference: grounded (ref_loc, quote) | internal (quote) | unsupported | assumption (TBD-n) | not-attribution",
       "terms": "undefined terms, one concept under several names, numbering format",
       "vague": "obligations with vague wording or no criterion",
       "outcomes": "every final output or external change has a step that produces it: covered (quote) | finding | not-an-outcome",
       "examples": "the same example person, record, date or amount stays consistent"}


def profile_ask(work, step):
    """What a profile check asks: its bullet in the profile file (the model does not read that file)."""
    name = step.split(":", 1)[1]
    for p in profiles.selection(work) or []:
        f = HERE.parent / "reference" / "profiles" / f"{p}.md"
        m = re.search(rf"^- \*\*{re.escape(name)}\*\* — (.+)$", f.read_text(encoding="utf-8"), re.M) if f.exists() else None
        if m:
            return m.group(1)
    return None


class Out:
    def __init__(self):
        self.lines, self.size = [], 0

    def add(self, *lines):
        for line in lines:
            self.lines.append(line); self.size += len(line) + 1

    def room(self, more=0):
        return self.size + more < BUDGET

    def text(self):
        return "\n".join(self.lines) + "\n"


def read(path, default=None):
    p = Path(path)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def write(path, data):
    p = Path(path); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def sh(script, *args):
    """(exit code, whole output) of one script; its output is not what the model sees, so it is not counted."""
    r = subprocess.run([sys.executable, str(HERE / script), *map(str, args), "--verbose"], capture_output=True, text=True,
                       env={**os.environ, "RULE_CHECK_INTERNAL": "1"})
    return r.returncode, (r.stdout + r.stderr).strip()


def state():
    st = read(WORK / "rc_state.json")
    if st is None:
        sys.exit("no run: start with rc.py prep")
    return st


def pick(lines, pattern, limit=6):
    return [l for l in lines.splitlines() if re.search(pattern, l)][:limit]


# ---------------------------------------------------------------- document blocks
def blocks_of(doc, path, role, start_number):
    """Consecutive sections up to the budget; a section larger than it is cut by lines."""
    rows = list(parse_lines(path))
    at = {loc: i for i, (loc, _) in enumerate(rows)}
    starts = sorted({at.get(s["start"], 0) for s in section_inventory.scan_doc(Path(path))} | {0})
    size = lambda a, b: sum(len(t) + 6 for _, t in rows[a:b])
    out, first = [], 0
    for a, b in zip(starts, starts[1:] + [len(rows)]):
        if a > first and size(first, b) > BUDGET - 2500:
            out.append((first, a)); first = a
        while size(first, b) > BUDGET - 2500:
            cut = first + 1
            while size(first, cut + 1) <= BUDGET - 2500:
                cut += 1
            out.append((first, cut)); first = cut
    if first < len(rows):
        out.append((first, len(rows)))
    return [{"id": f"{role}-{start_number + n}", "role": role, "doc": doc, "file": str(path), "from": a, "to": b, "done": False}
            for n, (a, b) in enumerate(out)]


def show_block(st, block, out):
    rows = list(parse_lines(block["file"]))
    ref = block["role"] == "ref"
    sections = {s["start"]: s["id"] for s in (read(WORK / "ref_sections.json", {}).get("sections", [])) if s["id"].split("#")[0] == block["doc"]}
    left = sum(not b["done"] for b in st["blocks"])
    out.add(f"=== DOCUMENT BLOCK {block['id']} ({block['doc']}; {left} block(s) left) ===",
            ("Reference: return block, classes (every § below), rules/facts (atomic, with source.section), graph nodes/edges if any."
             if ref else "Target: return block, graph (performs, shows, uses-param, same-as, list, traces-to), internal (contradictions you see)."),
            "Record: rc.py record - <<'EOF' {…} EOF")
    page = None
    for loc, text in rows[block["from"]:block["to"]]:
        m = re.match(r"p(\d+):(.+)$", loc)
        if m and m.group(1) != page:
            page = m.group(1); out.add(f"== p{page}")
        if loc in sections:
            out.add(f"§ {sections[loc]}")
        out.add(f"{m.group(2) if m else loc}| {text}")


def mark_block(st, bid):
    block = next((b for b in st["blocks"] if b["id"] == bid), None)
    if block is None:
        return [f"block: no such block {bid}"]
    block["done"] = True
    import graph_checks, graph_store
    folder = graph_store.folder_of(WORK)
    if folder:
        info = graph_store.meta(folder)
        at = {loc: i for i, (loc, _) in enumerate(parse_lines(block["file"]))}
        done = {s["id"]: s["hash"] for s in info.get("sections", []) if s["doc"] == block["doc"] and block["from"] <= at.get(s["start"], -1) < block["to"]}
        info.setdefault("sections_read", {}).update(done)
        graph_store.write_json(folder / graph_store.META_FILE, info)
        progress.checkpoint(WORK, "graph_blocks", [bid])
    return []


# ---------------------------------------------------------------- what is open
def register():
    return load_rules(WORK / "rules.json") if (WORK / "rules.json").exists() else []


def open_rules():
    done = read(WORK / "results.json", {})
    return [r for r in register() if r["id"] not in done]


def open_checks(only=None):
    out = []
    skipped = progress.load(WORK / "progress.json")["steps"]
    for step, title, spec, needs_review in checks.catalogue(WORK):
        if (only and step != only) or (skipped.get(step) or {}).get("state") == "skipped":
            continue
        data, have = read(checks.path_of(WORK, step)), read(checks.path_of(WORK, step, True), {})
        if data is None:
            continue
        todo = [i for i in data["items"] if i["id"] not in have]
        review = needs_review and not data["items"] and "_review" not in have
        if todo or review:
            out.append((step, title, todo, review))
    return out


def show_checks(found, out):
    for step, title, todo, review in found:
        ask = ASK.get(step) or (profile_ask(WORK, step) if step.startswith("profile:") else None) or title
        out.add(f"--- check {step}: {ask}  [{', '.join(checks.verdicts_allowed(step))}] (finding: issue, fix)")
        if review:
            out.add("  no candidate: look yourself, then _review (or add items with +1)")
        for n, x in enumerate(todo):
            line = f"  {x['id']} {x['loc']}: {x['text'][:140]}" + (f"  [{x['why'][:120]}]" if x.get("why") else "") + (f"  ref items: {x['ref_items']}" if x.get("ref_items") else "")
            if not out.room(len(line)):
                out.add(f"  … {len(todo) - n} more: they come after these are recorded"); return
            out.add(line)


def show_rules(rules, size, number, out):
    st = state()
    patterns, _ = id_index.load_patterns(None, WORK, None)
    concepts = param_check.load_concepts(None, profiles.active(WORK))[0]
    block = rules[(number - 1) * size:number * size] if number else rules[:size]
    while block:          # the character budget decides, the size is the upper limit
        plan = plan_reads.plan(st["target_text"], block, patterns, concepts, around=1)          # the documents were read in full already
        if len(plan_reads.render(plan)) + sum(len(plan_reads.quote(r)) + 12 for r in block) < BUDGET - out.size or len(block) <= 5:
            break
        block = block[:max(5, len(block) * 3 // 4)]
    if not block:
        return
    write(WORK / "read_plan.json", plan)
    out.add(f"=== RULE BLOCK: {len(block)} rule(s), {len(rules) - len(block)} more after it. Give each its own result and evidence (rc.py record). ===")
    out.add(*[f"{r['id']}{' (fact)' if r.get('kind') == 'fact' else ''}: {plan_reads.quote(r)[:150]}" for r in block])
    for line in plan_reads.render(plan).splitlines():
        if not out.room(len(line) + 200):
            (WORK / "read_plan.md").write_text(plan_reads.render(plan), encoding="utf-8")
            out.add(f"… plan cut: the whole of it is {WORK}/read_plan.md"); break
        out.add(line)


def pending_later():
    """Everything that follows the rules: [(label, function(out))]."""
    todo = []
    params, judged = read(WORK / "params.json", {}), read(WORK / "param_verdicts.json", {})
    conflicts = [c for c in params.get("conflicts", []) if c["id"] not in judged]
    if conflicts:
        todo.append(("parameter conflicts", lambda out: out.add("--- parameter conflicts (params: real | not-a-conflict + note)",
                     *[f"  {c['id']} [{', '.join(c['kinds'])}] " + " ; ".join(c["places"])[:400] for c in conflicts])))
    sections = read(WORK / "self_sections.json", {})
    unclassified = [c for c in sections.get("candidates", []) if not c.get("class")]
    if unclassified:
        todo.append(("own-rule candidates", lambda out: out.add("--- rules the target declares itself (self_classes: rules | not-rules + reason; then self_rules rows and self_results)",
                     *[f"  {json.dumps(c, ensure_ascii=False)[:300]}" for c in unclassified])))
    mine, done = read(WORK / "self_rules.json", {}), read(WORK / "self_results.json", {})
    rows = [r for r in (mine.get("rules", mine) if isinstance(mine, dict) else mine) if r["id"] not in done]
    if rows:
        todo.append(("own rules", lambda out: out.add("--- own rules without a result (self_results)", *[f"  {r['id']}: {plan_reads.quote(r)[:200]}" for r in rows])))
    found = open_checks()
    if found:
        todo.append(("checks", lambda out: show_checks(found, out)))
    steps = progress.load(WORK / "progress.json")["steps"]
    if not (WORK / "internal.md").exists() and (steps.get("internal") or {}).get("state") != "skipped":
        todo.append(("internal findings", lambda out: out.add("--- internal consistency: give internal_md (references, IDs, values, names, screens vs body) and internal (IF-n bound to rules)")))
    if state().get("reviews") and not (WORK / "per_person.md").exists():
        todo.append(("review comments", show_reviews))
    log = read(WORK / "visual_log.json", [])
    pages = [r for r in log if r.get("checked") is not True and not str(r.get("skipped_reason", "")).strip()]
    if pages:
        todo.append(("visual pages", lambda out: show_visual([int(r["page"]) for r in pages], out)))
    if depth.of(WORK) != "quick" and (steps.get("graph") or {}).get("state") != "skipped":
        sh("graph.py", "check", "--work", WORK)
        checked = read(WORK / "graph_check.json", {}) or {}
        gaps = [g for g in checked.get("gaps", {}) if g not in checked.get("justified", {})]
        if gaps:
            todo.append(("graph gaps", lambda out: out.add(f"--- graph: {len(gaps)} place(s) without a node (gaps: one reason each, or add nodes): " + " ; ".join(gaps[:150]))))
    return todo


def show_reviews(out):
    st = state()
    out.add("--- review comments", REVIEW_ASK)
    for f in st["reviews"]:
        meta = read(WORK / "ex" / f"{Path(f).stem}.json", {}) or {}
        for n, c in enumerate(meta.get("comments", []), 1):
            out.add(f"  {Path(f).name} #{n} {c.get('author')} @{c.get('loc')} on «{str(c.get('anchor_text'))[:120]}»: {c.get('text')}")
        for c in meta.get("tracked_changes", []):
            out.add(f"  {Path(f).name} tracked {c.get('type')} by {c.get('author')} @{c.get('loc')}: «{str(c.get('text'))[:160]}»")
        if not meta.get("comments") and not meta.get("tracked_changes"):
            out.add(f"  {Path(f).name}: no comments were extracted; rc.py read work/ex/{Path(f).stem}.txt")


def audit_items(out):
    """Runs the audit plan when everything else is judged; True while rows are open."""
    steps = progress.load(WORK / "progress.json")["steps"]
    if (steps.get("self-audit") or {}).get("state") == "skipped" or not register():
        return False
    seed = os.environ.get("RULE_CHECK_SEED")          # reproducible test runs only
    code, text = sh("matrix.py", "audit-plan", WORK / "rules.json", WORK / "results.json", *(["--seed", seed] if seed else []))
    if code:
        out.add("self-audit cannot start yet:", *text.splitlines()[-4:]); return True
    audit = read(WORK / "self_audit.json")
    todo = [i for i in audit["planned"] if i not in audit["checks"]]
    if not todo:
        return False
    import matrix
    every, res, _ = matrix.audit_inputs(argparse.Namespace(rules=str(WORK / "rules.json"), results=str(WORK / "results.json")))
    rules = {r["id"]: r for r in every}          # the register, own rules and the judged check items
    rows = {loc: t for f in state()["target_text"] for loc, t in parse_lines(f)}
    out.add(f"=== SELF-AUDIT: {len(todo)} row(s), one block. Re-read the source; record audit (and results for a changed verdict, with a note). ===")
    for i in todo:
        v = res.get(i) or {}
        cited = [f"    {loc}| {rows[loc][:150]}" for loc in re.findall(r"p\d+:L\d+|\b[PL]\d+\b", f"{v.get('evidence', '')} {v.get('target_loc', '')}") if loc in rows][:3]
        r = rules.get(i, {})
        what = plan_reads.quote(r) or f"{r.get('label', '')} at {(r.get('source') or {}).get('page', '')}"
        said = (v.get("verdict") or {}).get("verdict") if isinstance(v.get("verdict"), dict) else ""
        line = [f"  {i} [{v.get('result', '')}] «{what[:100]}»" + (f" judged {said}" if said else "") + f" evidence: {str(v.get('evidence', ''))[:160]}", *cited]
        if not out.room(sum(map(len, line))):
            out.add("  … the rest follows"); break
        out.add(*line)
    return True


def next_work(out, size=50, number=None):
    st = state()
    blocks = [b for b in st["blocks"] if not b["done"]]
    if blocks:
        show_block(st, blocks[0], out); return
    if not st.get("scanned"):
        args = ["scan", "all", "--target", *st["target_text"], "--work", WORK] + (["--ref", *st["ref_text"]] if st["ref_text"] else [])
        code, text = sh("checks.py", *args)
        if code:
            out.add("checks could not be scanned:", *text.splitlines()[-5:])
        st["scanned"] = True; write(WORK / "rc_state.json", st)
        if depth.of(WORK) != "full":
            out.add(sh("matrix.py", "depth", WORK / "rules.json", WORK / "results.json")[1].splitlines()[0])
    sections = [s["id"] for s in read(WORK / "ref_sections.json", {}).get("sections", []) if not s.get("class")]
    if sections:
        out.add("--- sections without a class (classes): " + ", ".join(sections[:60])); return
    if not register():
        out.add("--- the register is empty: record rules"); return
    groups = open_checks("groups")
    if groups:          # first: a group rule adds sub-rules that then need results
        show_checks(groups, out); return
    rules = open_rules()
    if rules:
        show_rules(rules, size, number, out); return
    todo = pending_later()
    if todo:
        for _, show in todo:
            if not out.room(500):
                out.add("… more follows"); break
            show(out)
        return
    if not audit_items(out):
        out.add("=== all judged: run rc.py finish ===")


def sheet(pdf, pages, path):
    """A PDF of only the pages to be looked at, so one Read call takes up to 20 of them and no other page is opened; None without pypdf."""
    try:
        import pypdf
        reader, writer = pypdf.PdfReader(str(pdf)), pypdf.PdfWriter()
        for n in pages:
            writer.add_page(reader.pages[n - 1])
        with open(path, "wb") as f:
            writer.write(f)
        return path
    except Exception:          # no pypdf, or a PDF it cannot copy: fall back to ranges of the original
        return None


def show_visual(pages, out):
    import visual_inventory
    st = state()
    pages = sorted(set(pages))
    made = sheet(st["target_file"], pages, WORK / "visual_sheet.pdf") if len(visual_inventory.batches(pages)) > 1 else None
    out.add("--- visual pass: Read ALL these in ONE message (pages parameter), then record one visual list with a row per DOCUMENT page, method «Read <file> pages a-b» naming the call that showed it")
    if made:
        calls = [f"{a}-{min(a + 19, len(pages))}" for a in range(1, len(pages) + 1, 20)]
        out.add(f"  {made}: pages " + " ; ".join(calls), "  sheet page → document page: " + ", ".join(f"{i}→{n}" for i, n in enumerate(pages, 1)))
    else:
        out.add(f"  {st['target_file']}: pages " + " ; ".join(visual_inventory.batches(pages)))


# ---------------------------------------------------------------- recording
def part_file(data):
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    json.dump(data, f, ensure_ascii=False); f.close()
    return f.name


def merge_rows(path, rows, key=None):
    data = read(path, [] if key is None else {key: []})
    have = data if key is None else data.setdefault(key, [])
    index = {x["id"]: n for n, x in enumerate(have)}
    for x in rows:
        if x.get("id") in index:
            have[index[x["id"]]] = x
        else:
            index[x.get("id")] = len(have); have.append(x)
    write(path, data)


def apply(part):
    """Dispatch every key to the script that validates it: (what was recorded, errors)."""
    st = state()
    done, errors = [], []

    def run(label, script, *args):
        code, text = sh(script, *args)
        if code:
            errors.extend(f"{label}: {l.strip()}" for l in text.splitlines() if l.startswith(("  ", "REJECTED")) and l.strip() != "REJECTED:")
            if not errors or not errors[-1].startswith(label):
                errors.append(f"{label}: {text.splitlines()[-1] if text else 'failed'}")
        else:
            done.append(f"{label}: {text.splitlines()[0][:90] if text else 'ok'}")

    unknown = set(part) - {"block", "classes", "rules", "graph", "results", "self_results", "checks", "params", "self_classes", "self_rules",
                           "internal", "internal_md", "tbd", "visual", "audit", "gaps", "skip", "per_person"}
    errors += [f"unknown key {k!r}" for k in sorted(unknown)]
    for step, reason in (part.get("skip") or {}).items():
        run(f"skip {step}", "progress.py", "step", WORK / "progress.json", step, "skipped", "--reason", reason)
    if part.get("classes"):
        run("classes", "section_inventory.py", "classify", WORK / "ref_sections.json", part_file(part["classes"]))
    if part.get("rules"):
        bad = [x for x in part["rules"] if not x.get("id") or not (x.get("source") or {}).get("quote")]
        errors += [f"rules: {x.get('id', '(no id)')}: needs id and source.quote" for x in bad]
        merge_rows(WORK / "rules.json", [x for x in part["rules"] if x not in bad], "rules")
        done.append(f"rules: {len(part['rules']) - len(bad)} added, register {len(register())}")
    if part.get("graph"):
        run("graph", "graph.py", "add", part_file(part["graph"]), "--work", WORK)
    for key, name in (("internal", "internal.json"), ("tbd", "tbd.json")):
        if key in part:
            merge_rows(WORK / name, part[key]); done.append(f"{key}: {len(part[key])}")
    if "internal_md" in part:
        (WORK / "internal.md").write_text(part["internal_md"].rstrip() + "\n", encoding="utf-8"); done.append("internal.md written")
    if part.get("per_person"):
        (WORK / "per_person.md").write_text(part["per_person"].rstrip() + "\n", encoding="utf-8"); done.append("per_person.md written")
    if part.get("params"):
        run("params", "param_check.py", "verdict", WORK / "param_verdicts.json", part_file(part["params"]))
    if part.get("self_classes"):
        run("self_classes", "self_rules.py", "classify", WORK / "self_sections.json", part_file(part["self_classes"]))
    if part.get("self_rules"):
        merge_rows(WORK / "self_rules.json", part["self_rules"], "rules"); done.append(f"self_rules: {len(part['self_rules'])}")
    for step, verdicts in (part.get("checks") or {}).items():
        run(f"checks {step}", "checks.py", "verdict", step, part_file(verdicts), "--work", WORK)
    for key, name in (("results", "results.json"), ("self_results", "self_results.json")):
        if part.get(key):
            run(key, "matrix.py", "set-bulk", WORK / name, part_file(part[key]))
    if part.get("visual"):
        run("visual", "visual_inventory.py", "record", WORK / "visual_log.json", part_file(part["visual"]))
    if part.get("audit"):
        run("audit", "matrix.py", "audit-record", WORK / "rules.json", WORK / "results.json", WORK / "self_audit.json", part_file(part["audit"]))
    if part.get("gaps"):
        run("gaps", "graph.py", "justify", part_file(part["gaps"]), "--work", WORK)
    if part.get("block") and not errors:
        errors += mark_block(st, part["block"]); write(WORK / "rc_state.json", st)
    return done, errors


# ---------------------------------------------------------------- commands
def cmd_prep(a, out):
    WORK.mkdir(exist_ok=True)
    run_state = progress.load(WORK / "progress.json").get("run")
    old = read(WORK / "rc_state.json")
    inputs = [hashlib.sha256(Path(f).read_bytes()).hexdigest() if Path(f).is_file() else str(f) for f in [a.target, *a.ref, *(a.review or [])]]
    new = a.fresh or not run_state or run_state.get("finished") or bool(old and old.get("inputs") != inputs)
    if new:
        code, text = sh("progress.py", "start", WORK / "progress.json", "--depth", a.depth, *(["--fresh"] if a.fresh else []))
        out.add(*text.splitlines()[:2])
        WORK.mkdir(exist_ok=True)
        stale = [WORK / n for n in JUDGED if (WORK / n).exists()] if old and not a.fresh else []
        if stale:
            aside = WORK / progress.ASIDE / f"rc-{len(list((WORK / progress.ASIDE).glob('rc-*'))) + 1:03d}"
            aside.mkdir(parents=True)
            for f in stale:
                shutil.move(str(f), str(aside / f.name))
            out.add(f"new run: the judgements of the earlier one are in {aside} (not taken over)")
    notes = []

    def run(label, script, *args, keep=r"WARNING|NOTE|izlenen|tracked"):
        code, text = sh(script, *args)
        if code:
            notes.append(f"!! {label} FAILED: {text.splitlines()[-1] if text else code}")
        else:
            notes.extend(f"{label}: {l.strip()[:200]}" for l in pick(text, keep, 4))
        return code, text

    files = [a.target, *a.ref, *(a.review or [])]
    pdf = str(a.target).lower().endswith(".pdf")
    docx = str(a.target).lower().endswith(".docx")
    extra = ["--tables"] if pdf else []
    source = a.docx_source or next((r for r in a.review or [] if str(r).lower().endswith(".docx")), None)          # to verify merged words
    review = ["--docx-source", source] if source else []
    run("env", "env_check.py", "--json", WORK / "env.json", keep=r"visual pass|PyYAML.*(missing|not )|pdftotext.*missing")
    if run("extract", "extract.py", *files, *review, *extra, "-o", WORK / "ex")[0]:
        out.add(*notes); return
    target = WORK / "ex" / f"{Path(a.target).stem}.txt"
    refs = [WORK / "ex" / f"{Path(r).stem}.txt" for r in a.ref]
    run("profile", "doc_profile.py", target, *(["--profile", a.profile] if a.profile else []), "-o", WORK / "profile.json", keep=r"^(?!Read ).")
    run("prefixes", "prefixes.py", target, *refs, "-o", WORK / "prefixes.json", keep=r"->|switch|RC")
    if a.names:
        run("identity", "section_inventory.py", "identity", "--target", target, "--files", *a.ref, "--names", *a.names, "-o", WORK / "doc_identity.json", keep=r"^(?!.*add it to the section inventory)(?!->)")
    elif a.no_names:
        sh("progress.py", "step", WORK / "progress.json", "identity", "skipped", "--reason", "the user named no document")
    internal = [f"{target}@{e['internal_section']['heading']}" for e in (read(WORK / "doc_identity.json", {}) or {}).get("documents", []) if e.get("status") == "internal-section"]
    run("sections", "section_inventory.py", "scan", *refs, *internal, "-o", WORK / "ref_sections.json", keep=r"WARNING")
    run("graph", "graph.py", "build", "--target", target, "--ref", *refs, "--work", WORK, *(["--from", a.earlier] if a.earlier else []), keep=r"NOTE|reused|update|nodes")
    run("ids", "id_index.py", target, "-o", WORK / "id_index.json", keep=r"WARNING")
    run("xref", "xref_check.py", target, "--numbers", "--also-numbers", *refs, "-o", WORK / "xref_report.md", keep=r"WARNING|undefined|duplicate")
    run("self-rules", "self_rules.py", "scan", target, "-o", WORK / "self_sections.json", keep=r"WARNING")
    run("params", "param_check.py", "scan", "--target", target, "--ref", *refs, "-o", WORK / "params.json", keep=r"conflict candidate")
    shown = a.target
    if docx:
        run("docx→pdf", "docx_to_pdf.py", a.target, "-o", WORK / "docx_pdf", keep=r"Visual pass|skipped")
        made = WORK / "docx_pdf" / f"{Path(a.target).stem}.pdf"
        shown = made if made.exists() else None
    if shown and str(shown).lower().endswith(".pdf"):
        run("visual", "visual_inventory.py", "scan", shown, "-o", WORK / "visual_inventory.json", keep=r"^(?!.*Read batches).*(text-only|NOT detected|pages)")
    else:
        sh("progress.py", "step", WORK / "progress.json", "visual", "skipped", "--reason", "no page images for this target")
    blocks = []
    for f in refs:
        blocks += blocks_of(doc_stem(f), f, "ref", len(blocks) + 1)
    blocks += blocks_of(doc_stem(target), target, "target", len(blocks) + 1)
    done = set() if new else {(b["doc"], b["from"], b["to"]) for b in (old or {}).get("blocks", []) if b["done"]}
    for b in blocks:
        b["done"] = (b["doc"], b["from"], b["to"]) in done
    write(WORK / "rc_state.json", {"target_file": str(shown or a.target), "target": str(a.target), "inputs": inputs, "refs": [str(r) for r in a.ref], "reviews": [str(r) for r in a.review or []],
                                   "target_text": [str(target)], "ref_text": [str(f) for f in refs], "blocks": blocks, "scanned": False})
    out.add(f"prep done: {len(files)} file(s), {len(blocks)} document block(s) to read, details in {WORK}/", *list(dict.fromkeys(notes))[:25])
    next_work(out)


def cmd_candidates(a, out):
    next_work(out, a.size, a.block)


def cmd_record(a, out):
    if a.help_verdicts:
        out.add(VERDICTS); return
    if not a.part:
        sys.exit("rc.py record <part.json | ->")
    raw = sys.stdin.read() if a.part == "-" else Path(a.part).read_text(encoding="utf-8")
    try:
        part = json.loads(raw)
    except ValueError as e:
        sys.exit(f"the part is not JSON: {e}")
    done, errors = apply(part)
    images = {(r.get("doc"), r.get("method")) for r in part.get("visual") or [] if r.get("checked") is True and str(r.get("method", "")).startswith("Read")}
    output.note(WORK, sent_chars=len(raw), image_reads=len(images))
    out.add("recorded: " + " | ".join(done) if done else "nothing recorded")
    if errors:
        out.add(f"REJECTED ({len(errors)}): fix and record these again", *[f"  {e}" for e in errors])
        return 1
    next_work(out, a.size)


def cmd_finish(a, out):
    st = state()
    if st.get("reviews") and not (WORK / "per_person.md").exists():
        out.add("the review comments are not judged yet (part key per_person):"); show_reviews(out); return 1
    code, text = sh("graph.py", "check", "--work", WORK)
    skipped = (progress.load(WORK / "progress.json")["steps"].get("graph") or {}).get("state") == "skipped"
    if code and not skipped:
        out.add("graph check (justify gaps with the part key gaps):", *pick(text, r"GAP|ERROR|error", 30))
    env = ["--env", WORK / "env.json"] + (["--visual", WORK / "docx_pdf" / "visual_status.json"] if (WORK / "docx_pdf" / "visual_status.json").exists() else [])
    code, text = sh("matrix.py", "coverage", WORK / "rules.json", WORK / "results.json", "-o", WORK / "coverage.md", *env)
    if code:
        out.add("coverage failed:", *text.splitlines()[-6:]); return 1
    title = a.title or f"**Target:** {Path(st['target']).name}  **Reference:** {', '.join(Path(r).name for r in st['refs'])}"
    parts = ["# Rule Check Report", title, "", (WORK / "coverage.md").read_text(encoding="utf-8")]
    if (WORK / "internal.md").exists():
        parts.append((WORK / "internal.md").read_text(encoding="utf-8"))
    seen = [f"- p{r['page']}: {r['findings']}" for r in read(WORK / "visual_log.json", []) if r.get("checked") is True]
    if seen:
        parts += ["## Visual pass findings", *seen]
    if st.get("reviews"):
        parts += ["## Review comments", re.sub(r"(?m)^## ", "### ", (WORK / "per_person.md").read_text(encoding="utf-8"))]
    report = WORK / "report.md"
    report.write_text("\n".join(parts) + "\n", encoding="utf-8")
    code, text = sh("matrix.py", "verify", WORK / "rules.json", report)
    if code:
        out.add(*text.splitlines()[:40]); return 1
    deliver = WORK / "deliver"
    shutil.rmtree(deliver, ignore_errors=True); deliver.mkdir()
    import graph_store
    folder = graph_store.folder_of(WORK)
    for f in [report, WORK / "rules.json", WORK / "results.json", WORK / "per_person.md"] + ([folder / n for n in ("graph.jsonl", "graph_meta.json", "process_model.yaml", "invariants.yaml", "changelog.md")] if folder else []):
        if f.exists():
            shutil.copy(f, deliver / f.name)
    if folder and (folder / "text").is_dir():
        shutil.copytree(folder / "text", deliver / "text")
    with zipfile.ZipFile(WORK / "deliver.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(deliver.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(deliver))
    out.add(text.splitlines()[-1], f"report: {report}; hand the user {deliver}/ (or {WORK}/deliver.zip)")


def cmd_read(a, out):
    output.note(WORK, file_reads=1)
    rows = list(parse_lines(a.file)) if str(a.file).endswith(".txt") else [(str(n), l) for n, l in enumerate(Path(a.file).read_text(encoding="utf-8", errors="replace").splitlines(), 1)]
    if a.pages:
        first, _, last = a.pages.partition("-")
        want = {f"p{n}" for n in range(int(first), int(last or first) + 1)}
        rows = [(l, t) for l, t in rows if l.split(":")[0] in want]
    for loc, text in rows:
        if not out.room(len(text)):
            out.add("… cut here: ask for fewer pages"); break
        out.add(f"{loc}| {text}")


def main():
    global WORK
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", default="work")
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("prep"); p.add_argument("target"); p.add_argument("--ref", nargs="+", required=True); p.add_argument("--review", nargs="+"); p.add_argument("--names", nargs="+")
    p.add_argument("--no-names", action="store_true"); p.add_argument("--docx-source"); p.add_argument("--from", dest="earlier"); p.add_argument("--profile"); p.add_argument("--fresh", action="store_true"); p.add_argument("--depth", choices=depth.LEVELS, default="full"); p.set_defaults(f=cmd_prep)
    p = sp.add_parser("candidates"); p.add_argument("--block", type=int); p.add_argument("--size", type=int, default=50); p.set_defaults(f=cmd_candidates)
    p = sp.add_parser("record", description=__doc__ + "\n" + VERDICTS, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("part", nargs="?"); p.add_argument("--size", type=int, default=50); p.add_argument("--help-verdicts", action="store_true"); p.set_defaults(f=cmd_record)
    p = sp.add_parser("finish"); p.add_argument("--title"); p.set_defaults(f=cmd_finish)
    p = sp.add_parser("read"); p.add_argument("file"); p.add_argument("--pages"); p.set_defaults(f=cmd_read)
    a = ap.parse_args()
    WORK = Path(a.work)
    out = Out()
    code = 1
    try:
        code = a.f(a, out) or 0
    finally:
        text = out.text()
        sys.stdout.write(text)
        try:
            output.record(WORK, "rc", a.cmd, len(text), len(text), False)
        except OSError:
            pass
    sys.exit(code)


if __name__ == "__main__":
    main()
