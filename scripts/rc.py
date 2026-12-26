#!/usr/bin/env python3
"""The whole document workflow in four commands. Only `candidates` prints text to judge, each unit once; `record` prints counts, open work
and rejections (at most 15 lines) and nothing of what it was given. One tool call: record … && candidates.

  rc.py prep TARGET --ref REF [REF …] [--review R …] [--names "Annex B" … | --no-names] [--profile p] [--fresh] [--depth quick|standard|full]
             [--docx-source target.docx] [--from .rule-check/<earlier doc>]
  rc.py candidates [--again] [--block N] [--size 50]   the next work not shown yet: document block, rule block, checks, visual pages, audit
  rc.py record part.json | -                    record a part (- reads standard input); one part may cover several shown units
  rc.py finish [--title "…"]                    coverage, report, verify, deliverables in work/deliver/
  rc.py read FILE [--pages 3-5]                 read extracted text through the counter

Part: one JSON object; every key is optional.
  block        id (or list of ids) printed with a document block (marks it read)
  classes      {section id: {"class": "rule-bearing|fact|open-question|descriptive-only", "reason": "…"}}
  rules        [{"id","source":{"doc","section","loc" | "page"+"quote"},"type","keywords":[…],"importance","parent","member","kind":"fact"}]
               loc (p3:L4 or p3:L9-14, as printed) instead of quote when the rule is that whole line: the script copies the words
  graph        {"nodes":[{"id","type","label","attrs","src":{"doc","loc","quote"}}],"edges":[{"from","to","type","attrs","src"}]}
  results / self_results   {id: {"result","evidence","target_loc","issue","fix","severity","members"}}
               «@p3:L4» in evidence is replaced by the location and words of that target line; «R-001,R-004» / «R-001–R-011» as id: ➖ only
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
import checks, compact, depth, id_index, output, param_check, plan_reads, prefixes, profiles, progress, section_inventory
from id_index import parse_lines, doc_stem
from matrix import load_rules

BUDGET = 24000          # characters one output may carry: more would be cut off by the tool
LINES = 15              # lines record and finish may print
PER_OUTPUT = 100        # check candidates in one output (and one part)
# what a run judged: a NEW run must not take these over, or their rules would never be judged again (the graph stays: update mode)
JUDGED = ("results.json", "self_results.json", "rules.json", "self_rules.json", "ref_sections.json", "self_sections.json", "doc_identity.json",
          "param_verdicts.json", "ref_graph.json", "internal.json", "internal.md", "tbd.json", "visual_log.json", "self_audit.json", "checks", "read_plan.json",
          "report.md", "rc_state.json", "per_person.md", "visual_sheet.json")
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
def section_starts(rows, path):
    at = {loc: i for i, (loc, _) in enumerate(rows)}
    return sorted({at[s["start"]] for s in section_inventory.scan_doc(Path(path)) if s["start"] in at})


def blocks_of(doc, path, role, start_number):
    """Consecutive sections up to the budget, measured on the compact view the model reads; a section larger than it is cut
    between items. A block is a range of rows of the extracted file."""
    rows = list(parse_lines(path))
    starts = section_starts(rows, path)
    items = compact.View(rows, starts, keep=starts).items()
    cost = [len(it["label"]) + len(it["text"]) + 3 for it in items]
    first_item = {it["first"]: n for n, it in enumerate(items)}
    bounds = sorted({first_item[s] for s in starts if s in first_item} | {0})
    limit, out, first = BUDGET - 2500, [], 0
    size = lambda a, b: sum(cost[a:b]) + 8 * len({compact.page_of(rows[it["first"]][0]) for it in items[a:b]})
    for a, b in zip(bounds, bounds[1:] + [len(items)]):
        if a > first and size(first, b) > limit:
            out.append((first, a)); first = a
        while size(first, b) > limit:
            cut = first + 1
            while size(first, cut + 1) <= limit:
                cut += 1
            out.append((first, cut)); first = cut
    if first < len(items):
        out.append((first, len(items)))
    rng = [(items[a]["first"], items[b - 1]["last"] + 1) for a, b in out if b > a]
    if rng:          # rows before the first item or after the last one (furniture only) belong to the outer blocks
        rng[0] = (0, rng[0][1]); rng[-1] = (rng[-1][0], len(rows))
        rng = [(a, rng[n + 1][0] if n + 1 < len(rng) else b) for n, (a, b) in enumerate(rng)]
    return [{"id": f"{role}-{start_number + n}", "role": role, "doc": doc, "file": str(path), "from": a, "to": b, "done": False}
            for n, (a, b) in enumerate(rng)]


def view_of(block):
    """What a block shows: its rows, the section marks, their row indexes and the compact view."""
    rows = list(parse_lines(block["file"]))
    sections = {s["start"]: s["id"] for s in (read(WORK / "ref_sections.json", {}).get("sections", [])) if s["id"].split("#")[0] == block["doc"]}
    at = {loc: i for i, (loc, _) in enumerate(rows)}
    keep = set(section_starts(rows, block["file"])) | {at[l] for l in sections if l in at}
    return rows, sections, at, compact.View(rows, keep | {block["from"], block["to"]}, keep=keep)


def items_by_loc(st, role):
    """{doc: {location as printed (p3:L9 or p3:L9-14): the text of that item}} of the documents of one role."""
    out = {}
    for block in st["blocks"]:
        if block["role"] != role:
            continue
        rows, _, _, view = view_of(block)
        found = out.setdefault(block["doc"], {})
        for it in view.items():
            if block["from"] <= it["first"] < block["to"]:
                text = rows[it["first"]][1]
                for i in range(it["first"] + 1, it["last"] + 1):
                    text = view.glue(text, rows[i][1])
                found[it["loc"]] = found[rows[it["first"]][0]] = (text, it["first"])
    return out


def target_lines(st):
    """{location: words} of the target: every line by itself (rule blocks print single lines) and every joined range p3:L9-14."""
    out = {loc: text for f in st["target_text"] for loc, text in parse_lines(f)}
    for found in items_by_loc(st, "target").values():
        for loc, (text, _) in found.items():
            if re.search(r"L\d+-\d+$", loc):
                out[loc] = text if len(text) <= 600 else text[:600] + " …"
    return out


def resolve_locs(st, rows):
    """rules with source.loc and no quote get the text of that line as quote (and its page). Returns the rejected rows' errors."""
    wanted = [x for x in rows if (x.get("source") or {}).get("loc") and not x["source"].get("quote")]
    if not wanted:
        return []
    docs = items_by_loc(st, "ref")
    sections = {s["id"]: s for s in read(WORK / "ref_sections.json", {}).get("sections", [])}
    at = {b["doc"]: {loc: i for i, (loc, _) in enumerate(parse_lines(b["file"]))} for b in st["blocks"] if b["role"] == "ref"}

    def place(src):
        """(document, first row) of source.loc, however the line is written."""
        name = src.get("doc") or str(src.get("section", "")).split("#")[0] or (next(iter(docs)) if len(docs) == 1 else "")
        doc = name if name in docs else doc_stem(name) if name else ""
        found = docs.get(doc, {}).get(str(src.get("loc")))
        return (doc, found[1]) if found else None

    taken = [(place(r["source"]), r.get("id")) for r in register() if (r.get("source") or {}).get("loc")]
    wanted_at = [place(x["source"]) for x in wanted]
    errors = []
    for n, x in enumerate(wanted):
        src = dict(x["source"])
        doc = (wanted_at[n] or ("",))[0]
        found = docs.get(doc, {}).get(str(src["loc"]))
        section = sections.get(src.get("section"))
        if not found:
            errors.append(f"rules: {x.get('id', '(no id)')}: source.loc is no line of the reference")
        elif section and not at[doc].get(section["start"], 0) <= found[1] <= at[doc].get(section["end"], len(at[doc])):
            errors.append(f"rules: {x.get('id', '(no id)')}: source.loc is not in its source.section")
        elif wanted_at.count(wanted_at[n]) > 1 or any(at_ == wanted_at[n] and i != x.get("id") for at_, i in taken):
            errors.append(f"rules: {x.get('id', '(no id)')}: two rules on one line: give each its own source.quote")
        else:
            src["quote"] = found[0]
            m = re.match(r"p(\d+):", str(src["loc"]))
            if m:
                src.setdefault("page", int(m.group(1)))
            x["source"] = src
    return errors


POINTER = re.compile(r"@(p\d+:L\d+(?:-\d+)?|[PLT]\w*\d)\b")


def expand_rows(st, rows):
    """results / self_results: «@p3:L4» in evidence becomes the location with the words of that target line."""
    docs, errors, out = None, [], {}
    for rid, v in rows.items():
        if not isinstance(v, dict) or "@" not in f"{v.get('evidence', '')}{v.get('target_loc', '')}":
            out[rid] = v; continue
        if docs is None:
            docs = target_lines(st)
        unknown = []

        def words(m):
            if m.group(1) not in docs:
                unknown.append(m.group(1)); return m.group(0)
            return f"{m.group(1)} «{docs[m.group(1)]}»"
        v = {**v, "evidence": POINTER.sub(words, str(v.get("evidence", "")))}
        if v.get("target_loc"):
            v["target_loc"] = POINTER.sub(r"\1", str(v["target_loc"]))
        if unknown:
            errors.append(f"results: {rid}: no such target line {', '.join(unknown)}")
        else:
            out[rid] = v
    return out, errors


def shared_rules(rows):
    """A key «R-001,R-004» or «R-001–R-011» gives several rules one row: only for ➖ (every other result needs its own evidence)."""
    order, errors, out = [r["id"] for r in register()], [], {}
    for key, v in rows.items():
        ids = []
        for part in key.split(","):
            ends = [x.strip() for x in re.split(r"–|\.\.", part)]
            if len(ends) == 2 and all(x in order for x in ends) and order.index(ends[0]) <= order.index(ends[1]):
                ids += [i for i in order[order.index(ends[0]):order.index(ends[1]) + 1] if i.rsplit("-", 1)[0] == ends[0].rsplit("-", 1)[0]]
            else:
                ids.append(part.strip())
        if len(ids) > 1 and not str((v or {}).get("result", "")).startswith("➖"):
            errors.append(f"results: {key}: one row for several rules only for ➖")
        else:
            out.update({i: v for i in ids})
    return out, errors


def shared_keys(verdicts):
    """«id1,id2» in check or parameter verdicts: the same verdict for each."""
    out = {}
    for key, v in verdicts.items():
        ids = [key] if key.startswith(("group:", "+", "_")) else [x.strip() for x in key.split(",") if x.strip()]
        out.update({i: v for i in ids})
    return out


def show_block(st, block, out):
    ref = block["role"] == "ref"
    rows, sections, at, view = view_of(block)
    left = sum(not b["done"] for b in st["blocks"])
    out.add(f"=== DOCUMENT BLOCK {block['id']} ({block['doc']}; {left} block(s) left) ===",
            ("Reference: return block, classes (every § below), rules/facts (atomic, with source.section), graph nodes/edges if any."
             if ref else "Target: return block, graph (performs, shows, uses-param, same-as, list, traces-to), internal (contradictions you see)."),
            "Judge now; record later with other units (block: a list).")
    if compact.joined(view, block["from"], block["to"]):
        out.add("L9-14 = lines 9 to 14 joined: cite the first line (p<page>:L9).")
    note = compact.furniture_note(view, block["from"], block["to"])
    if note:
        out.add(note)
    out.add(*compact.render(view, block["from"], block["to"], {at[l]: f"§ {sid}" for l, sid in sections.items() if l in at}, dedupe=not ref))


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


# ---------------------------------------------------------------- the register of the same reference, reused
REGISTER_VERSION = 1          # raise when what a cached register holds changes


def register_file(ref_text):
    """.rule-check/_register/<key>.json; the key is the EXTRACTED text of the references and their names, so a changed document or
    a changed extraction gives another key."""
    h = hashlib.sha256(f"v{REGISTER_VERSION}".encode())
    for f in ref_text:
        h.update(f"\0{Path(f).stem}\0".encode() + Path(f).read_bytes())
    return WORK.resolve().parent / ".rule-check" / "_register" / f"{h.hexdigest()[:24]}.json"


def of_reference(st, name):
    return name in {doc_stem(f) for f in st["ref_text"]}


def keep_graph(st, part):
    """Remember what the model added to the graph about the reference: another target gets a new graph."""
    nodes = [n for n in part.get("nodes", []) if of_reference(st, doc_stem(str((n.get("src") or {}).get("doc", ""))))]
    edges = part.get("edges", [])
    if nodes or edges:
        data = read(WORK / "ref_graph.json", {"nodes": [], "edges": []})
        data["nodes"] += [n for n in nodes if n not in data["nodes"]]
        data["edges"] += [e for e in edges if e not in data["edges"]]
        write(WORK / "ref_graph.json", data)


def save_register(st):
    """Only after a verified report: the rules, section classes, TBDs and graph rows of the reference (not of the target)."""
    classes = {x["id"]: {"class": x["class"], "reason": x.get("reason", "")} for x in read(WORK / "ref_sections.json", {}).get("sections", [])
               if x.get("class") and of_reference(st, x["id"].split("#")[0])}
    rules = []
    for r in register():
        src = r.get("source") or {}
        name = str(src.get("section", "")).split("#")[0] or doc_stem(str(src.get("doc", "")))
        if not r.get("parent") and not r.get("member") and (not name or name != doc_stem(st["target_text"][0])):
            rules.append(r)          # group members are asked for again by the groups check
    if not rules or not classes or not all(b["done"] for b in st["blocks"] if b["role"] == "ref"):
        return
    graph = read(WORK / "ref_graph.json", {"nodes": [], "edges": []})
    named = set(re.findall(r"TBD-\d+", json.dumps([rules, classes])))          # other TBDs may be about this target
    tbd = [t for t in read(WORK / "tbd.json", []) if t.get("id") in named]
    ids = {n.get("id") for n in graph["nodes"]}
    graph["edges"] = [e for e in graph["edges"] if e.get("from") in ids and e.get("to") in ids]
    write(register_file(st["ref_text"]), {"rules": rules, "classes": classes, "tbd": tbd, "graph": graph})


def reuse_register(st, cached):
    """Fill a new run from the cache; the reference blocks count as read. Returns the notes for prep."""
    write(WORK / "rules.json", {"rules": cached["rules"]})
    have = {x["id"] for x in read(WORK / "ref_sections.json", {}).get("sections", [])}
    classes = {k: v for k, v in cached["classes"].items() if k in have}
    failed = []
    if classes and sh("section_inventory.py", "classify", WORK / "ref_sections.json", part_file(classes))[0]:
        failed.append("section classes")
    if cached.get("tbd"):
        write(WORK / "tbd.json", cached["tbd"])
    graph = cached.get("graph") or {}
    if graph.get("nodes"):
        write(WORK / "ref_graph.json", graph)
        if sh("graph.py", "add", part_file(graph), "--work", WORK)[0]:
            failed.append("graph rows")
    for block in [b for b in st["blocks"] if b["role"] == "ref"]:
        mark_block(st, block["id"])
    st["reused"] = len(cached["rules"])
    ids = [r["id"] for r in cached["rules"]]
    return [f"REGISTER REUSED (same reference text): {len(ids)} rules {ids[0]} … {ids[-1]}; the reference is not shown again (search.py for its text; "
            "new rows need new IDs; --fresh reads it anew)", *[f"!! not restored: {x}" for x in failed]]


# ---------------------------------------------------------------- what is open
def register():
    return load_rules(WORK / "rules.json") if (WORK / "rules.json").exists() else []


def open_rules():
    done = read(WORK / "results.json", {})
    return [r for r in register() if r["id"] not in done]


def open_checks(only=None):
    out = []
    skipped = progress.load(WORK / "progress.json")["steps"]
    rules = None
    for step, title, spec, needs_review in checks.catalogue(WORK):
        if (only and step != only) or (skipped.get(step) or {}).get("state") == "skipped":
            continue
        data, have = read(checks.path_of(WORK, step)), read(checks.path_of(WORK, step, True), {})
        if data is None:
            continue
        todo = [i for i in data["items"] if i["id"] not in have]
        if todo:
            rules = register() if rules is None else rules
            auto = checks.closures(WORK, step, spec, todo, checks.Sources(WORK, data["inputs"]), rules)
            todo = [i for i in todo if i["id"] not in auto]
        review = needs_review and not data["items"] and "_review" not in have
        if todo or review:
            out.append((step, title, todo, review))
    return out


def show_checks(found, out, shown):
    """The unshown candidates of all checks, grouped by check, at most PER_OUTPUT of them; adds what it showed to `shown`."""
    count = 0
    for step, title, todo, review in found:
        units = {}          # key to record under -> line
        if review and f"check:{step} _review" not in shown:
            units["_review"] = "  no candidate: look yourself, then _review (or add items with +1)"
        if step == "groups":          # one judgement per group wording
            same = {}
            for x in todo:
                if f"check:{step} {x['id']}" not in shown:
                    same.setdefault(checks.fold_group(x), []).append(x)
            for word, xs in same.items():
                units[" ".join(x["id"] for x in xs)] = f"  group:{word} ×{len(xs)} ({', '.join(x['id'] for x in xs)[:80]}): {xs[0]['text'][:100]}"
        else:
            for x in todo:
                if f"check:{step} {x['id']}" not in shown:
                    units[x["id"]] = (f"  {x['id']} {x['loc']}: {x['text'][:130]}" + (f"  [{x['why'][:50]}]" if x.get("why") else "")
                                      + (f"  ref items: {str(x['ref_items'])[:150]}" if x.get("ref_items") else ""))
        if not units:
            continue
        ask = ASK.get(step) or (profile_ask(WORK, step) if step.startswith("profile:") else None) or title
        head = f"--- check {step}: {ask}  [{', '.join(checks.verdicts_allowed(step))}] (finding: issue, fix)"
        if count >= PER_OUTPUT or not out.room(len(head) + 400):
            return count
        out.add(head)
        for key, line in units.items():
            if count >= PER_OUTPUT or not out.room(len(line)):
                return count
            out.add(line)
            shown.update(f"check:{step} {i}" for i in key.split())
            count += 1
    return count


def show_rules(rules, size, number, out):
    st = state()
    patterns, _ = id_index.load_patterns(None, WORK, None)
    concepts = param_check.load_concepts(None, profiles.active(WORK))[0]
    block = rules[(number - 1) * size:number * size] if number else rules[:size]
    while block:          # the character budget decides, the size is the upper limit
        plan = plan_reads.plan(st["target_text"], block, patterns, concepts, around=1)          # the documents were read in full already
        if len(plan_reads.render_compact(plan)) + sum(len(plan_reads.quote(r)) + 12 for r in block) < BUDGET - out.size or len(block) <= 5:
            break
        block = block[:max(5, len(block) * 3 // 4)]
    if not block:
        return []
    write(WORK / "read_plan.json", plan)
    out.add(f"=== RULE BLOCK: {len(block)} rule(s), {len(rules) - len(block)} more after it. Give each its own result and evidence (rc.py record). ===")
    whole = None if st.get("reused") else 150          # reused register: these lines are all the model sees of the reference
    out.add(*[f"{r['id']}{' (fact)' if r.get('kind') == 'fact' else ''}: {plan_reads.quote(r)[:whole]}" for r in block])
    for line in plan_reads.render_compact(plan).splitlines():
        if not out.room(len(line) + 200):
            (WORK / "read_plan.md").write_text(plan_reads.render(plan), encoding="utf-8")
            out.add(f"… plan cut: the whole of it is {WORK}/read_plan.md"); break
        out.add(line)
    return [r["id"] for r in block]


def pending_later():
    """Everything that follows the rules, except the checks: [(key, function(out))]."""
    todo = []
    params, judged = read(WORK / "params.json", {}), read(WORK / "param_verdicts.json", {})
    conflicts = [c for c in params.get("conflicts", []) if c["id"] not in judged]
    if conflicts:
        todo.append(("params " + " ".join(c["id"] for c in conflicts), lambda out: out.add("--- parameter conflicts (params: real | not-a-conflict + note)",
                     *[f"  {c['id']} [{', '.join(c['kinds'])}] " + " ; ".join(c["places"])[:400] for c in conflicts])))
    sections = read(WORK / "self_sections.json", {})
    unclassified = [c for c in sections.get("candidates", []) if not c.get("class")]
    if unclassified:
        todo.append(("own-candidates", lambda out: out.add("--- rules the target declares itself (self_classes: rules | not-rules + reason; then self_rules rows and self_results)",
                     *[f"  {json.dumps(c, ensure_ascii=False)[:300]}" for c in unclassified])))
    mine, done = read(WORK / "self_rules.json", {}), read(WORK / "self_results.json", {})
    rows = [r for r in (mine.get("rules", mine) if isinstance(mine, dict) else mine) if r["id"] not in done]
    if rows:
        todo.append(("own-rules " + " ".join(r["id"] for r in rows), lambda out: out.add("--- own rules without a result (self_results)", *[f"  {r['id']}: {plan_reads.quote(r)[:200]}" for r in rows])))
    steps = progress.load(WORK / "progress.json")["steps"]
    if not (WORK / "internal.md").exists() and (steps.get("internal") or {}).get("state") != "skipped":
        todo.append(("internal", lambda out: out.add("--- internal consistency: give internal_md (references, IDs, values, names, screens vs body) and internal (IF-n bound to rules)")))
    if state().get("reviews") and not (WORK / "per_person.md").exists():
        todo.append(("reviews", show_reviews))
    log = read(WORK / "visual_log.json", [])
    pages = [r for r in log if r.get("checked") is not True and not str(r.get("skipped_reason", "")).strip()]
    if pages:
        todo.append(("visual " + " ".join(str(r["page"]) for r in pages), lambda out: show_visual([int(r["page"]) for r in pages], out)))
    if depth.of(WORK) != "quick" and (steps.get("graph") or {}).get("state") != "skipped":
        sh("graph.py", "check", "--work", WORK)
        checked = read(WORK / "graph_check.json", {}) or {}
        gaps = [g for g in checked.get("gaps", {}) if g not in checked.get("justified", {})]
        if gaps:
            todo.append(("graph", lambda out: out.add(f"--- graph: {len(gaps)} place(s) without a node (gaps: one reason each, or add nodes): " + " ; ".join(gaps[:150]))))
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


def audit_items(out, shown):
    """Runs the audit plan when everything else is judged; True while rows are open."""
    steps = progress.load(WORK / "progress.json")["steps"]
    if (steps.get("self-audit") or {}).get("state") == "skipped" or not register():
        return False
    seed = os.environ.get("RULE_CHECK_SEED")          # reproducible test runs only
    code, text = sh("matrix.py", "audit-plan", WORK / "rules.json", WORK / "results.json", *(["--seed", seed] if seed else []))
    if code:
        out.add("self-audit cannot start yet:", *text.splitlines()[-4:]); return True
    audit = read(WORK / "self_audit.json")
    left = [i for i in audit["planned"] if i not in audit["checks"]]
    if not left:
        return False
    todo = [i for i in left if f"audit:{i}" not in shown]
    if not todo:
        out.add(waiting(f"{len(left)} self-audit row(s)")); return True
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
        if said == checks.AUTO:
            said += f" ({str(v['verdict'].get('note', ''))[:100]})"
        line = [f"  {i} [{v.get('result', '')}] «{what[:None if state().get('reused') else 100]}»" + (f" judged {said}" if said else "") + f" evidence: {str(v.get('evidence', ''))[:160]}", *cited]
        if not out.room(sum(map(len, line))):
            out.add("  … the rest follows"); break
        out.add(*line); shown.add(f"audit:{i}")
    return True


NOTHING_MORE = "(record now: nothing more to show until you do)"


def extra(out, show):
    """Add one more unit to the output if the whole of it fits (a cut output would lose text already marked as shown)."""
    unit = Out()
    show(unit)
    if out.lines and not out.room(unit.size + len(NOTHING_MORE)):
        return False
    out.add(*unit.lines)
    return True


def waiting(what):
    return f"shown and not recorded yet: {what}. Record them, then rc.py candidates (to see them again: --again)."


def next_work(out, size=50, number=None):
    """Print the next unit that has not been shown yet."""
    st = state()
    shown = set(st.get("shown", []))
    try:
        _next(st, shown, out, size, number)
    finally:
        st["shown"] = sorted(shown)
        write(WORK / "rc_state.json", st)


def _next(st, shown, out, size, number):
    blocks = [b for b in st["blocks"] if not b["done"]]
    if blocks:
        new = [b for b in blocks if f"block:{b['id']}" not in shown]
        if not new:
            out.add(waiting(f"document block(s) {', '.join(b['id'] for b in blocks)}")); return
        for block in new:
            if not extra(out, lambda o: show_block(st, block, o)):
                return
            shown.add(f"block:{block['id']}")
        out.add(NOTHING_MORE); return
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
    if show_checks(open_checks("groups"), out, shown):          # first: a group rule adds sub-rules that then need results
        return
    rules = open_rules()
    new = rules if number else [r for r in rules if f"rule:{r['id']}" not in shown]
    if new:
        ids = show_rules(new, size, number, out)
        shown.update(f"rule:{i}" for i in ids)
        if number or len(ids) < len(new):          # the checks and what follows go with the LAST rule block
            return
    found = open_checks()
    show_checks(found, out, shown)
    if any(f"check:{step} {i}" not in shown for step, _, todo_, review in found for i in [x["id"] for x in todo_] + ["_review"] * bool(review)):
        return
    todo = pending_later()
    for key, show in [(key, show) for key, show in todo if key not in shown]:
        if not extra(out, show):
            return
        shown.add(key)
    if out.lines:
        out.add(NOTHING_MORE); return
    open_ = [f"{len(rules)} rule(s)"] * bool(rules) + [f"check {s}" for s, *_ in found] + [k.split()[0] for k, _ in todo]
    if open_:
        out.add(waiting(", ".join(open_[:8]))); return
    if not audit_items(out, shown):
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
    if not made:
        (WORK / "visual_sheet.json").unlink(missing_ok=True)
    if made:
        write(WORK / "visual_sheet.json", {str(n): i for i, n in enumerate(pages, 1)})          # document page -> sheet page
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
    """Dispatch every key to the script that validates it: (what was recorded, errors, warnings). Nothing of the part is echoed."""
    st = state()
    done, errors, warnings = [], [], []

    def run(label, count, script, *args):
        code, text = sh(script, *args)
        warnings.extend(f"{label}: {l[len('WARNING:'):].strip()}" for l in text.splitlines() if l.startswith("WARNING:"))
        bad = []
        if code:
            bad = [f"{label}: {l.strip()}" for l in text.splitlines() if l.startswith("  ")] or [f"{label}: {text.splitlines()[-1] if text else 'failed'}"]
            errors.extend(bad)
        if count - len(bad) > 0:
            done.append(f"{label} {count - len(bad)}")

    unknown = set(part) - {"block", "classes", "rules", "graph", "results", "self_results", "checks", "params", "self_classes", "self_rules",
                           "internal", "internal_md", "tbd", "visual", "audit", "gaps", "skip", "per_person"}
    errors += [f"unknown key {k!r}" for k in sorted(unknown)]
    for step, reason in (part.get("skip") or {}).items():
        run(f"skip {step}", 1, "progress.py", "step", WORK / "progress.json", step, "skipped", "--reason", reason)
    if part.get("classes"):
        run("classes", len(part["classes"]), "section_inventory.py", "classify", WORK / "ref_sections.json", part_file(part["classes"]))
    if part.get("rules"):
        part = {**part, "rules": [dict(x) for x in part["rules"]]}
        located = resolve_locs(st, part["rules"])
        errors += located
        bad = [x for x in part["rules"] if not x.get("id") or not (x.get("source") or {}).get("quote")]
        errors += [f"rules: {x.get('id', '(no id)')}: needs id and source.quote or source.loc" for x in bad
                   if not any(e.startswith(f"rules: {x.get('id')}:") for e in located)]
        have = {r["id"]: r for r in register()}
        again = sum(1 for x in part["rules"] if x not in bad and have.get(x["id"]) == x)
        if again:
            warnings.append(f"rules: {again} were in the register already, unchanged: not counted again")
        merge_rows(WORK / "rules.json", [x for x in part["rules"] if x not in bad], "rules")
        done.append(f"rules {len(part['rules']) - len(bad) - again} (register {len(register())})")
    if part.get("graph"):
        before = len(errors)
        run("graph", 1, "graph.py", "add", part_file(part["graph"]), "--work", WORK)
        if len(errors) == before:
            keep_graph(st, part["graph"])
    for key, name in (("internal", "internal.json"), ("tbd", "tbd.json")):
        if key in part:
            merge_rows(WORK / name, part[key]); done.append(f"{key} {len(part[key])}")
    if "internal_md" in part:
        (WORK / "internal.md").write_text(part["internal_md"].rstrip() + "\n", encoding="utf-8"); done.append("internal.md")
    if part.get("per_person"):
        (WORK / "per_person.md").write_text(part["per_person"].rstrip() + "\n", encoding="utf-8"); done.append("per_person.md")
    if part.get("self_classes"):
        run("self_classes", len(part["self_classes"]), "self_rules.py", "classify", WORK / "self_sections.json", part_file(part["self_classes"]))
    if part.get("self_rules"):
        merge_rows(WORK / "self_rules.json", part["self_rules"], "rules"); done.append(f"self_rules {len(part['self_rules'])}")
    part = {**part, **({"params": shared_keys(part["params"])} if part.get("params") else {}),
            **({"checks": {k: shared_keys(v) for k, v in part["checks"].items()}} if part.get("checks") else {})}
    total = sum(len(v) for v in (part.get("checks") or {}).values())
    if total > PER_OUTPUT:
        warnings.append(f"checks: {total} verdicts in one part; keep a part at {PER_OUTPUT} or fewer")
    for step, verdicts in (part.get("checks") or {}).items():
        run(f"checks {step}", len(verdicts), "checks.py", "verdict", step, part_file(verdicts), "--work", WORK)
    if part.get("params"):
        run("params", len(part["params"]), "param_check.py", "verdict", WORK / "param_verdicts.json", part_file(part["params"]))
    for key, name in (("results", "results.json"), ("self_results", "self_results.json")):
        if part.get(key):
            rows, shared = shared_rules(part[key]) if key == "results" else (part[key], [])
            rows, pointed = expand_rows(st, rows)
            errors += shared + pointed
            if rows:
                run(key, len(rows), "matrix.py", "set-bulk", WORK / name, part_file(rows))
    if part.get("visual"):
        run("visual", len(part["visual"]), "visual_inventory.py", "record", WORK / "visual_log.json", part_file(part["visual"]))
    if part.get("audit"):
        run("audit", len(part["audit"]), "matrix.py", "audit-record", WORK / "rules.json", WORK / "results.json", WORK / "self_audit.json", part_file(part["audit"]))
    if part.get("gaps"):
        run("gaps", len(part["gaps"]), "graph.py", "justify", part_file(part["gaps"]), "--work", WORK)
    ids = part.get("block") or []
    ids = [ids] if isinstance(ids, str) else ids
    if ids and any(e.startswith(("classes", "rules", "graph")) for e in errors):
        errors.append("block: not marked read: record the rejected rows again with block")
    else:
        for bid in ids:
            errors += mark_block(st, bid)
        write(WORK / "rc_state.json", st)
        done += [f"block {len(ids)}"] if ids else []
    return done, errors, warnings


def rejections(errors, room):
    """One line per kind of rejection, with the ids it concerns; quoted content is left out."""
    kinds = {}
    for e in errors:
        m = re.match(r"^([\w ]+(?:[:\w-]+)??): (?:((?:\+|group:)?[^\s:]+|page \d+[^:]*): )?(.*)$", e, re.S)
        label, key, why = m.groups() if m else ("", None, e)
        why = re.sub(r"\[[^\]]*\]|\{[^}]*\}|«[^»]*»", "[…]", " ".join(why.split()))[:110]
        kinds.setdefault((label, why), []).append(key)
    lines = []
    for (label, why), keys in kinds.items():
        named = [k for k in keys if k]
        lines.append(f"  {label}{': ' if label else ''}{why}" + (f" ×{len(keys)}: {', '.join(named[:8])}"[:90] + (" …" if len(named) > 8 else "") if named else ""))
    return lines if len(lines) <= room else lines[:room - 1] + [f"  … {len(lines) - room + 1} more kind(s) of rejection"]


def open_work():
    """Counts only."""
    st = state()
    blocks = sum(not b["done"] for b in st["blocks"])
    counts = [("document blocks", blocks)]
    if not blocks:
        counts += [("rules without a result", len(open_rules()))]
        if st.get("scanned"):
            counts += [("check candidates", sum(len(t) for _, _, t, _ in open_checks()))]
    log = read(WORK / "visual_log.json", [])
    counts.append(("visual pages", sum(1 for r in log if r.get("checked") is not True and not str(r.get("skipped_reason", "")).strip())))
    return ", ".join(f"{k} {n}" for k, n in counts if n) or "no block, rule, candidate or page"


def mark_steps(final=False):
    """Record the steps whose work is complete as done (a skip stays a skip)."""
    st = state()
    blocks_done = lambda role: all(b["done"] for b in st["blocks"] if b["role"] == role)
    done = [n for n, name in (("profile", "profile.json"), ("identity", "doc_identity.json"), ("internal", "internal.md")) if (WORK / name).exists()]
    sections = read(WORK / "ref_sections.json", {}).get("sections", [])
    if blocks_done("ref") and sections and all(s.get("class") for s in sections):
        done.append("reference")
    params, judged = read(WORK / "params.json"), read(WORK / "param_verdicts.json", {})
    if params and all(c["id"] in judged for c in params.get("conflicts", [])):
        done.append("params")
    inventory = read(WORK / "visual_inventory.json")
    if inventory:
        import visual_inventory
        if not visual_inventory.evaluate(inventory, read(WORK / "visual_log.json"))[2]:
            done.append("visual")
    if st.get("scanned") and blocks_done("ref") and blocks_done("target"):
        still = {s for s, *_ in open_checks()}
        done += [s for s, *_ in checks.catalogue(WORK) if s not in still and checks.path_of(WORK, s).exists()]
    if final:
        done += ["self-rules", "self-audit", "graph"]
    data = progress.load(WORK / "progress.json")
    for step in done:
        if (data["steps"].get(step) or {}).get("state") != "skipped":
            data["steps"][step] = {"state": "done", "reason": ""}
    progress.save(WORK / "progress.json", data)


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
    st = {"target_file": str(shown or a.target), "target": str(a.target), "inputs": inputs, "refs": [str(r) for r in a.ref], "reviews": [str(r) for r in a.review or []],
          "target_text": [str(target)], "ref_text": [str(f) for f in refs], "blocks": blocks, "scanned": False,
          **({} if new else {k: (old or {})[k] for k in ("reused",) if k in (old or {})})}
    write(WORK / "rc_state.json", st)
    cache = register_file(refs)
    if new and not a.fresh and not internal and cache.exists():          # a reference that is part of the target is never reused
        notes[:0] = reuse_register(st, read(cache))
        write(WORK / "rc_state.json", st)
    out.add(f"prep done: {len(files)} file(s), {len(blocks)} document block(s) to read, details in {WORK}/", *[n[:200 if n.startswith("REGISTER") else 160] for n in list(dict.fromkeys(notes))[:LINES - 4]], "next: rc.py candidates")


def cmd_candidates(a, out):
    if a.again:
        st = state(); st["shown"] = []; write(WORK / "rc_state.json", st)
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
    st = state()
    digest = hashlib.sha256(json.dumps(part, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
    again = digest in st.get("parts", [])
    done, errors, warnings = apply(part)
    if again:
        warnings.insert(0, "this same part was recorded before: nothing is counted again")
    else:
        images = {(r.get("doc"), r.get("method")) for r in part.get("visual") or [] if r.get("checked") is True and str(r.get("method", "")).startswith("Read")}
        output.note(WORK, sent_chars=len(raw), image_reads=len(images))
    if not errors:
        st = state(); st["parts"] = sorted(set(st.get("parts", [])) | {digest}); write(WORK / "rc_state.json", st)
    mark_steps()
    head = ["recorded: " + (", ".join(done) if done else "nothing")]
    head += [f"WARNING: {w}"[:200] for w in warnings[:3]] + [f"open: {open_work()}"]
    out.add(head[0][:600], *head[1:])
    if errors:
        out.add(f"REJECTED {len(errors)} (record these again):", *rejections(errors, LINES - len(head) - 2))
    out.add("next: rc.py candidates")
    return 1 if errors else 0


def cmd_finish(a, out):
    st = state()
    if st.get("reviews") and not (WORK / "per_person.md").exists():
        out.add("the review comments are not judged yet (part key per_person): rc.py candidates"); return 1
    code, text = sh("graph.py", "check", "--work", WORK)
    skipped = (progress.load(WORK / "progress.json")["steps"].get("graph") or {}).get("state") == "skipped"
    if code and not skipped:
        out.add("graph check (justify gaps with the part key gaps; they are listed by rc.py candidates):", *[l[:160] for l in pick(text, r"ERROR|error", 5)])
    env = ["--env", WORK / "env.json"] + (["--visual", WORK / "docx_pdf" / "visual_status.json"] if (WORK / "docx_pdf" / "visual_status.json").exists() else [])
    code, text = sh("matrix.py", "coverage", WORK / "rules.json", WORK / "results.json", "-o", WORK / "coverage.md", *env)
    if code:
        out.add("coverage failed:", *[l[:160] for l in text.splitlines()[-6:]]); return 1
    title = a.title or f"**Target:** {Path(st['target']).name}  **Reference:** {', '.join(Path(r).name for r in st['refs'])}"
    parts = ["# Rule Check Report", title, "", (WORK / "coverage.md").read_text(encoding="utf-8")]
    if st.get("reused"):
        parts.insert(3, f"- Rule register REUSED from an earlier verified run on the same reference text ({st['reused']} rules): the reference was not read again in this run.\n")
    if (WORK / "internal.md").exists():
        parts.append((WORK / "internal.md").read_text(encoding="utf-8"))
    seen = [f"- p{r['page']}: {r['findings']}" for r in read(WORK / "visual_log.json", []) if r.get("checked") is True]
    if seen:
        parts += ["## Visual pass findings", *seen]
    mark_steps()
    if st.get("reviews"):
        parts += ["## Review comments", re.sub(r"(?m)^## ", "### ", (WORK / "per_person.md").read_text(encoding="utf-8"))]
    report = WORK / "report.md"
    report.write_text("\n".join(parts) + "\n", encoding="utf-8")
    code, text = sh("matrix.py", "verify", WORK / "rules.json", report)
    if code:
        lines = text.splitlines()
        out.add(*[l[:160] for l in lines[:LINES - 4]], *([f"… {len(lines) - LINES + 4} more line(s)"] if len(lines) > LINES - 4 else [])); return 1
    mark_steps(final=True)
    if not any(e.get("status") == "internal-section" for e in (read(WORK / "doc_identity.json", {}) or {}).get("documents", [])):
        try:
            save_register(st)
        except OSError:
            pass          # a read-only folder only loses the reuse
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
    out.add(text.splitlines()[-1][:200], f"report: {report}; hand the user {deliver}/ (or {WORK}/deliver.zip)")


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
    p = sp.add_parser("candidates"); p.add_argument("--block", type=int); p.add_argument("--size", type=int, default=50); p.add_argument("--again", action="store_true"); p.set_defaults(f=cmd_candidates)
    p = sp.add_parser("record", description=__doc__ + "\n" + VERDICTS, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("part", nargs="?"); p.add_argument("--help-verdicts", action="store_true"); p.set_defaults(f=cmd_record)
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
