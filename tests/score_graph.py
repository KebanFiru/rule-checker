#!/usr/bin/env python3
"""Document graph (scenario 1f): the gate, the deterministic queries on a specification, a CV and a contract, with/without equivalence,
update mode and persistence. Usage: score_graph.py OUTDIR [RULE-MATRIX-WORK COVERAGE-WORK]   (the finished work folders of scenarios 1 and 1c)
What it shows: given the semantic edges committed in tests/graph/ (in real use the model writes them), the QUERIES put the planted defect
on the candidate list. Nothing here measures how well a model builds a graph."""
import os; os.environ["RULE_CHECK_VERBOSE"] = "1"          # the assertions read the full output, not the 10-line summary
import json, re, shutil, subprocess, sys
from pathlib import Path
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts")); sys.path.insert(0, str(REPO / "tests"))
import checks, gates, graph, graph_checks, judgement, progress
from docx_mini import build_docx
from generic_scenarios import CV, CONTRACT, SPEC, PAPER, REPORT
from graph_store import Graph
OUT = Path(sys.argv[1]).resolve(); shutil.rmtree(OUT, ignore_errors=True); OUT.mkdir(parents=True)
tot = []


def line(name, got, want):
    tot.append(got == want); print(("✓" if got == want else "✗"), f"{name}: {got}/{want}")


def run(cwd, script, *args):
    return subprocess.run([sys.executable, str(REPO / "scripts" / script), *args], capture_output=True, text=True, cwd=cwd)


def J(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def dump(p, data):
    Path(p).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def docx(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    build_docx(path, [("p", l) for l in text.strip().splitlines()])


EXAMPLES = "Screen S-1 lists Berk Aslan as approved.\nScreen S-2 lists Berk Aslan as rejected."
BUILD = ("build", "--target", "work/ex/target.txt", "--ref", "work/ex/ref.txt")


def prepare(name, sc, extra=""):
    d = OUT / name
    docx(d / "src/ref.docx", sc["ref"]); docx(d / "src/target.docx", sc["target"].strip() + "\n" + extra)
    run(d, "progress.py", "start", "work/progress.json")
    run(d, "extract.py", "src/target.docx", "src/ref.docx", "-o", "work/ex")
    run(d, "doc_profile.py", "work/ex/target.txt", "-o", "work/profile.json")
    run(d, "prefixes.py", "work/ex/target.txt", "work/ex/ref.txt", "-o", "work/prefixes.json")
    quote = sc["group"][0]
    dump(d / "work/rules.json", {"rules": [{"id": "R-001", "source": {"doc": "ref.docx", "page": 1, "quote": quote}, "quote": quote}]})
    return d


def scan(d):
    r = run(d, "checks.py", "scan", "all", "--target", "work/ex/target.txt", "--ref", "work/ex/ref.txt")
    if r.returncode: print(r.stdout, r.stderr)
    run(d, "param_check.py", "scan", "--target", "work/ex/target.txt", "--ref", "work/ex/ref.txt", "-o", "work/params.json")
    found = {c[0]: J(checks.path_of(d / "work", c[0]))["items"] for c in checks.catalogue(d / "work")}
    return found, [c["id"] for c in J(d / "work/params.json")["conflicts"]]


def build_graph(d, part):
    """build, the committed semantic edges as block 1, every remaining gap justified."""
    r = run(d, "graph.py", *BUILD)
    if r.returncode: print(r.stdout, r.stderr)
    committed = REPO / "tests/graph" / f"{part}.json"
    if not committed.exists():          # no semantic edges for this scenario: the skeleton alone, block read with nothing to add
        committed = d / "work/empty.json"
        dump(committed, {"nodes": [], "edges": []})
    r = run(d, "graph.py", "add", str(committed), "--block", "1")
    if r.returncode: print(r.stdout, r.stderr)
    run(d, "graph.py", "check")
    gaps = J(d / "work/graph_check.json")["gaps"]
    if gaps:
        dump(d / "work/gaps.json", {k: "checked: nothing here is a node" for k in gaps})
        run(d, "graph.py", "justify", "work/gaps.json")
    return r.returncode, run(d, "graph.py", "check")


# ---------------------------------------------------------------- equivalence with / without the graph, and the queries
found = {}
for name, sc, extra in (("spec", SPEC, EXAMPLES), ("cv", CV, ""), ("contract", CONTRACT, ""), ("paper", PAPER, ""), ("report", REPORT, "")):
    d = prepare(name, sc, extra)
    before, params_before = scan(d)
    added, r = build_graph(d, name)
    line(f"{name}: the semantic edges are accepted and graph check passes", (added, r.returncode), (0, 0))
    if r.returncode: print(r.stdout[:900])
    after, params_after = scan(d)
    found[name] = after
    lost = [(s, i["id"]) for s, items in before.items() for i in items if i["id"] not in {x["id"] for x in after[s]}]
    new = [i for s, items in after.items() for i in items if i["id"] not in {x["id"] for x in before[s]}]
    line(f"{name}: no candidate found without the graph is lost with it", lost, [])
    line(f"{name}: every extra candidate says it comes from the graph", [i["text"] for i in new if "graph" not in i.get("why", "")], [])
    print(f"  extra candidates with the graph: {len(new)}" + "".join(f"\n    {i['loc']}: {i['text'][:100]}" for i in new))
    line(f"{name}: the same parameter conflicts with and without the graph", params_after, params_before)


def why(name, step):
    return " || ".join(f"{i['text']} :: {i.get('why', '')}" for i in found[name][step])


line("spec (a) example data: the two statuses of one person are found by the query", ("«Berk Aslan» appears with different status" in why("spec", "examples"),
     "approved" in why("spec", "examples") and "rejected" in why("spec", "examples")), (True, True))
said = why("spec", "groups")
line("spec (b) group rule: the member without a performs edge is named", ("NO performs edge: Administrator, Student" in said, "Coordinator → " in said), (True, True))
line("spec (c) list: the member the target list lacks is named", "missing ['Host institution']" in why("spec", "lists"), True)
line("cv query (d): an attribution that traces to nothing in the reference", "traces-to ends in no node of a reference" in why("cv", "reverse"), True)
line("cv query (c): the missing attachment", "missing ['Reference list']" in why("cv", "lists"), True)
line("contract query (c): the missing clause", "missing ['Data protection']" in why("contract", "lists"), True)
line("contract query (b): the party's performs edges are listed", "Provider" in why("contract", "groups") and "Client" in why("contract", "groups"), True)
r = run(OUT / "cv", "graph.py", "query", "find", "--type", "position", "--attr", "end=2018")
line("cv query find: the position by its end date", ("position:beta" in r.stdout, "position:acme" in r.stdout), (True, False))
r = run(OUT / "contract", "graph.py", "query", "path", "party:client", "obligation:pay")
line("contract query path: party to obligation", "-performs->" in r.stdout, True)
r = run(OUT / "spec", "graph.py", "query", "neighbors", "ex:berk-aslan")
line("query neighbors: both screens, each with its source place", ("screen:S-1" in r.stdout and "screen:S-2" in r.stdout, "@target P28" in r.stdout), (True, True))
r = run(OUT / "spec", "graph.py", "query", "subgraph", "--rule", "R-001")
line("query subgraph --rule: nodes of the rule and where to read", ("FR-2" in r.stdout, "--- target " in r.stdout), (True, True))
r = run(OUT / "spec", "graph.py", "build", *BUILD[1:])
line("unchanged documents: the graph is reused, nothing to read again", ("reused" in r.stdout, "section blocks to read: none" in r.stdout), (True, True))

# ---------------------------------------------------------------- PDF documents: figures, table rows, page coverage
F = REPO / "tests/fixtures"
for name, target, ref, screens in (("pdf-ui", "coverage/target_ui.pdf", "coverage/ref_policy.pdf", (4, 5)), ("pdf-spec", "target_srs.pdf", "rules.pdf", ())):
    d = OUT / name; (d / "src").mkdir(parents=True)
    for f in (target, ref):
        shutil.copy(F / f, d / "src")
    t, r_ = Path(target).stem, Path(ref).stem
    run(d, "progress.py", "start", "work/progress.json")
    run(d, "extract.py", f"src/{t}.pdf", f"src/{r_}.pdf", "--tables", "-o", "work/ex")
    run(d, "doc_profile.py", f"work/ex/{t}.txt", "-o", "work/profile.json")
    texts_ = ("--target", f"work/ex/{t}.txt", "--ref", f"work/ex/{r_}.txt")
    conflicts = lambda: [c["id"] for c in J(d / "work/params.json")["conflicts"]] if not run(d, "param_check.py", "scan", *texts_, "-o", "work/params.json").returncode else None
    before = conflicts()
    r = run(d, "graph.py", "build", *texts_)
    g = Graph.load(d / ".rule-check" / t)
    if screens:
        line(f"{name}: figure nodes of the screen pages", sorted(p for p in screens if f"figure:{t}:p{p}" not in g.nodes), [])
    line(f"{name}: table rows are nodes", (r.returncode, bool(g.of_type("table-row"))), (0, True))
    dump(d / "work/empty.json", {"nodes": [], "edges": []})
    for n in range(1, 1 + len(graph_checks.open_blocks(J(d / ".rule-check" / t / "graph_meta.json")))):
        run(d, "graph.py", "add", "work/empty.json", "--block", str(n))
    run(d, "graph.py", "check")
    gaps = J(d / "work/graph_check.json")["gaps"]
    if name == "pdf-ui":
        line(f"{name}: pages without a node are listed", any(k.startswith("page:") for k in gaps), True)
    dump(d / "work/gaps.json", {k: "checked: nothing here is a node" for k in gaps})
    run(d, "graph.py", "justify", "work/gaps.json")
    r = run(d, "graph.py", "check")
    line(f"{name}: graph check passes", r.returncode, 0)
    if r.returncode: print(r.stdout[:900])
    line(f"{name}: the same parameter conflicts with and without the graph", conflicts(), before)


# ---------------------------------------------------------------- finished runs of other scenarios, with the graph added
def without_graph_lines(text):
    text = re.sub(r"(?ms)^## Document graph\n.*?(?=^## )", "", text)
    text = re.sub(r"(?ms)^## Cost summary.*?(?=^#|\Z)", "", text)
    return [l for l in text.splitlines() if not re.search(r"(?i)document graph|step graph|^- Skipped checks:", l)]


for label, work, target, ref in zip(("rule matrix (1)", "nothing skipped silently (1c)"), sys.argv[2:4], ("target_srs", "target_ui"), ("rules", "ref_policy")):
    d = OUT / f"finished-{target}"
    shutil.copytree(Path(work).resolve(), d / Path(work).name, symlinks=True)
    w = Path(work).name
    rules_, results_ = f"{w}/rules.json", f"{w}/results.json"
    cover = lambda: run(d, "matrix.py", "coverage", rules_, results_, "-o", f"{w}/coverage_eq.md").returncode
    cover(); plain = (d / w / "coverage_eq.md").read_text(encoding="utf-8")
    ids = [c["id"] for c in J(d / w / "params.json")["conflicts"]]
    texts_ = ("--target", f"{w}/ex/{target}.txt", "--ref", f"{w}/ex/{ref}.txt")
    run(d, "graph.py", "build", *texts_, "--work", w)
    dump(d / "empty.json", {"nodes": [], "edges": []})
    for n in range(1, 1 + len(graph_checks.open_blocks(J(d / ".rule-check" / target / "graph_meta.json")))):
        run(d, "graph.py", "add", "empty.json", "--block", str(n), "--work", w)
    run(d, "graph.py", "check", "--work", w)
    dump(d / "gaps.json", {k: "checked" for k in J(d / w / "graph_check.json")["gaps"]})
    run(d, "graph.py", "justify", "gaps.json", "--work", w)
    run(d, "progress.py", "step", f"{w}/progress.json", "graph", "done")
    run(d, "param_check.py", "scan", *texts_, "-o", f"{w}/params.json")
    cover(); graphed = (d / w / "coverage_eq.md").read_text(encoding="utf-8")
    (d / w / "report_eq.md").write_text("# R\n\n" + graphed + "\n" + (d / w / "internal.md").read_text(encoding="utf-8"), encoding="utf-8")
    r = run(d, "matrix.py", "verify", rules_, f"{w}/report_eq.md")
    line(f"{label}: the finished run still verifies with the graph", (r.returncode, "Document graph: version 1" in graphed), (0, True))
    if r.returncode: print(r.stdout[:900])
    differs = sorted(set(without_graph_lines(graphed)) ^ set(without_graph_lines(plain)))
    line(f"{label}: only the graph lines of the generated report differ", differs[:5], [])
    line(f"{label}: the same parameter conflicts with and without the graph", [c["id"] for c in J(d / w / "params.json")["conflicts"]], ids)

# ---------------------------------------------------------------- the gate
base = OUT / "spec"


def case(name, mutate, expect, results=None):
    copy = OUT / "case"; shutil.rmtree(copy, ignore_errors=True); shutil.copytree(base, copy)
    mutate(copy)
    got = graph_checks.evaluate(copy / "work", results)
    errors = " | ".join((got or {}).get("errors", []))
    ok = all(x in errors for x in expect) if expect else not errors
    line(f"gate: {name}", ok, True)
    if not ok: print("   ", errors[:600])


def rows(d, fn):
    p = d / ".rule-check/target/graph.jsonl"
    data = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()]
    data = fn(data) or data
    p.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in data), encoding="utf-8")


def meta(d, fn):
    p = d / ".rule-check/target/graph_meta.json"; data = J(p); fn(data); dump(p, data)


def node(data, nid):
    return next(x for x in data if x.get("id") == nid)


case("a complete graph passes", lambda d: None, [])
case("an unread block", lambda d: meta(d, lambda m: m.update(sections_read={})), ["not read yet"])
case("an unjustified gap", lambda d: meta(d, lambda m: m.update(gaps_justified={})), ["without a reason"])
case("a dangling edge", lambda d: rows(d, lambda x: [r for r in x if r.get("id") != "screen:S-1"]), ["dangling edge"])
case("a quote that is not at its place", lambda d: rows(d, lambda x: node(x, "FR-1")["src"].update(quote="never written")), ["source not in the text"])
case("a node without a source", lambda d: rows(d, lambda x: node(x, "FR-1").pop("src") and None), ["no source: FR-1"])
case("one ID on two nodes", lambda d: rows(d, lambda x: x + [{**node(x, "FR-1"), "id": "FR-1-again"}]), ["on two nodes"])
case("contradicts without a verified finding", lambda d: rows(d, lambda x: x + [{"from": "FR-1", "to": "FR-2", "type": "contradicts", "attrs": {}, "src": node(x, "FR-1")["src"]}]),
     ["only for a verified contradiction"])
case("extracted text changed after the build", lambda d: (d / "work/ex/target.txt").write_text((d / "work/ex/target.txt").read_text() + "P99\tnew line\n"),
     ["changed after the graph was built"])
case("evidence that cites only the graph", lambda d: None, ["points at the graph only"], {"R-001": {"result": "✅", "evidence": "the graph shows it"}})
case("evidence that cites the text too", lambda d: None, [], {"R-001": {"result": "✅", "evidence": "P11 FR-2 (found through the graph)"}})
case("evidence that cites an ID of the text", lambda d: None, [], {"R-001": {"result": "✅", "evidence": "FR-2 says so, found via the graph"}})
case("evidence that cites only the graph and a rule row", lambda d: None, ["points at the graph only"], {"R-001": {"result": "✅", "evidence": "same as R-002 in the graph"}})
r = run(base, "graph.py", "add", "work/bad.json") if dump(base / "work/bad.json", {"nodes": [{"id": "x", "type": "actor", "src": {"doc": "target", "loc": "P3", "quote": "nobody wrote this"}}]}) is None else None
line("add: a node whose quote is not in the text is rejected", (r.returncode != 0, "no source" in r.stdout), (True, True))
rules = J(base / "work/rules.json")["rules"]


def gate_summary(work):
    g = gates.collect(work, rules, {})
    return "\n".join(g["summary"]), [e for e in g["errors"] if "raph" in e or "«graph»" in e]


copy = OUT / "case"; shutil.rmtree(copy, ignore_errors=True); shutil.copytree(base, copy)
(copy / "work/graph_ref.json").unlink()
summary, errors = gate_summary(copy / "work")
line("gate: graph not built is rejected", ("Document graph: NOT RUN" in summary, bool(errors)), (True, True))
run(copy, "progress.py", "step", "work/progress.json", "graph", "skipped", "--reason", "no time")
summary, errors = gate_summary(copy / "work")
line("gate: a skip with a reason is accepted", ("Document graph: SKIPPED (no time)" in summary, errors), (True, []))
dump(copy / "work/graph_ref.json", {"dir": "../.rule-check/target"})
r = judgement.skip_conflicts(copy / "work", rules, {}, [], {}, judgement.Own(judgement.prefixes.load(copy / "work")[0]))
line("gate: a skip is rejected once the graph is built", any("«graph» is rejected" in e for e in r), True)

# ---------------------------------------------------------------- update mode, persistence, from scratch
P = REPO / "tests/fixtures/process"
up = OUT / "update"
for v in ("v1", "v2"):
    run(up.parent if False else OUT, "extract.py", str(P / f"process_{v}.docx"), "-o", str(up / v / "work/ex"))
    run(up / v, "doc_profile.py", f"work/ex/process_{v}.txt", "--profile", "requirements-spec", "-o", "work/profile.json")
first = ("build", "--target", "work/ex/process_v1.txt")
second = ("build", "--target", "work/ex/process_v2.txt", "--from", "../v1/.rule-check/process_v1")
run(up / "v1", "graph.py", *first)
shutil.copytree(up / "v2", up / "v2-no-text")
r = run(up / "v2", "graph.py", *second)
info = J(up / "v2/.rule-check/process_v2/graph_meta.json")
recheck = set(info.get("recheck", []))
line("update: a renamed new version is an update, not a new build", ("update to version 2" in r.stdout, info["version"]), (True, 2))
line("update: the changed steps are on the re-check list", sorted(x for x in ("SP-1.4", "SP-1.5", "SP-1.6") if x not in recheck), [])
line("update: the line-wrap-only step is not", "SP-1.2" in recheck, False)
shutil.rmtree(up / "v1/.rule-check/process_v1/text")
r = run(up / "v2-no-text", "graph.py", *second)
report = (up / "v2-no-text/.rule-check/process_v2/update.md").read_text(encoding="utf-8") if r.returncode == 0 else r.stderr
line("update from an uploaded graph without text/: says the changed lines are unknown", (r.returncode, "changed lines unknown" in report), (0, True))
saved = OUT / "uploaded"; saved.mkdir()
for n in ("graph.jsonl", "graph_meta.json"):
    shutil.copy(base / ".rule-check/target" / n, saved / n)
again = OUT / "again"; shutil.copytree(base, again); shutil.rmtree(again / ".rule-check")
r = run(again, "graph.py", *BUILD, "--from", str(saved))
c = run(again, "graph.py", "check")
line("uploaded graph without text/, same documents: reused and passes", (r.returncode, "reused" in r.stdout, c.returncode), (0, True, 0))
fresh = OUT / "fresh"; shutil.copytree(base, fresh)
run(fresh, "progress.py", "start", "work/progress.json", "--fresh")
line("--fresh moves the graph aside", ((fresh / ".rule-check/target/graph.jsonl").exists(), len(list((fresh / "work/_set_aside").rglob("graph.jsonl")))), (False, 1))

# ---------------------------------------------------------------- the process model is a view of the graph
m = OUT / "model"; shutil.copytree(up / "v1", m)
shutil.copy(P / "model_v1/process_model.yaml", m / ".rule-check/process_v1/process_model.yaml")
r = run(m, "graph.py", "sync")
x = graph_checks.examine(m / "work", m / ".rule-check/process_v1")
line("model: steps are imported and agree with the YAML", (r.returncode, [e for e in x["errors"] if "disagree" in e]), (0, []))
unsynced = OUT / "unsynced"; shutil.copytree(up / "v1", unsynced)
shutil.copy(P / "model_v1/process_model.yaml", unsynced / ".rule-check/process_v1/process_model.yaml")
x = graph_checks.examine(unsynced / "work", unsynced / ".rule-check/process_v1")
line("model: written after the build and never synced is reported", any("not in the graph" in e for e in x["errors"]), True)
g = Graph.load(m / ".rule-check/process_v1")
del g.edges[next(k for k, e in g.edges.items() if e["type"] == "precedes")]; g.save(m / ".rule-check/process_v1")
x = graph_checks.examine(m / "work", m / ".rule-check/process_v1")
line("model: an order the graph lost is reported", any("disagree" in e for e in x["errors"]), True)
print(f"\nSUMMARY: {'FULL' if all(tot) else 'GAPS'} {sum(tot)}/{len(tot)}")
