#!/usr/bin/env python3
"""The rc.py flow end to end on three document pairs, driven by what rc.py shows (rc_driver.py): score_rc.py OUTDIR
Request counts are compared with the old release's, measured by request_model.py (tests/README.md «Cost model»).
The judgements come from the answer key or the committed samples: this checks what is shown and recorded, not judgement."""
import json, re, shutil, subprocess, sys, tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tests")); sys.path.insert(0, str(REPO / "scripts"))
import request_model as model
from rc_driver import plan_lines
import compact
from id_index import parse_lines

REVIEW = {"reviews": [model.F / "review.docx"]}
OLD_REQUESTS = {"s1": 48, "s3": 47, "long": 121}          # d414f51
OUTPUT_LIMIT = 25000                                       # one tool result must hold the whole output
# the finding lines of the one-script-at-a-time scorers that must also hold for a run through rc.py; their other lines are about that
# scenario's own setup (skipped gates, review file, search.py files, copies without a graph)
FINDINGS = {"s1": ("score.py", ("Coverage table row count", "Planted rule violations caught", "Broken cross-references", "Broken references in the report",
                                "Screenshot/body mismatches in the report", "Extraction artifact flagged", "DOCX comments extracted",
                                "Tracked changes extracted", "Review comment verdict accuracy")),
            "s3": ("score_coverage.py", ("inventory: screen pages found", "inventory: vector-only data model page", "planted screen mismatches",
                                         "sections: AS-IS paragraph", "sections: target appendix scanned", "fact conflict reported",
                                         "identity: «Ek B» resolved", "identity: note at the top", "identity: rows from the target",
                                         "parameter: deviating reminder period", "report starts with the coverage summary"))}
failed = []


def check(name, ok, detail=""):
    print(f"{'✓' if ok else '✗'} rc: {name}" + ("" if ok else f"  {detail}"))
    if not ok:
        failed.append(name)


def rerun(d, sc):
    """After a finished run the same documents are judged again from the start; an unfinished run is continued."""
    work = d.cwd / "work"
    args = ["prep", sc["target"], "--ref", *sc["refs"], "--profile", sc["profile"], "--names", *sc["names"]]
    _, out = d.rc(*args)
    check("a reference that is partly inside the target is never reused", "REGISTER REUSED" not in out, out[:600])
    _, out = d.rc("candidates")
    check("rerun after finish: earlier verdicts are set aside, not taken over",
          not (work / "results.json").exists() and not (work / "rules.json").exists() and "=== DOCUMENT BLOCK ref-1" in out, out[:600])
    d.sent = set()
    part = d.answer(out)
    d.rc("record", "-", part=part)
    before = (work / "progress.json").read_text(encoding="utf-8"), (work / "rules.json").read_text(encoding="utf-8")
    _, out = d.rc("record", "-", part=part)
    after = (work / "progress.json").read_text(encoding="utf-8"), (work / "rules.json").read_text(encoding="utf-8")
    old, new = (json.loads(x[0]) for x in (before, after))
    check("the same part twice: a warning, nothing counted again", "this same part was recorded before" in out and before[1] == after[1]
          and old["rule_blocks"] == new["rule_blocks"] and old["tools"]["sent_chars"] == new["tools"]["sent_chars"], out)
    _, one = d.rc("candidates")
    _, two = d.rc("candidates")
    check("candidates shows a unit once; --again shows it once more", one.splitlines()[0] != two.splitlines()[0]
          and d.rc("candidates", "--again")[1].splitlines()[0] == one.splitlines()[0], (one[:200], two[:200]))
    rid = json.loads(after[1])["rules"][0]["id"]
    row = {"results": {rid: {"result": "➖", "evidence": "not applicable here: test"}}}
    d.rc("record", "-", part=row)
    _, out = d.rc("record", "-", part={"results": {**row["results"], json.loads(after[1])["rules"][1]["id"]: {"result": "➖", "evidence": "test"}}})
    blocks = json.loads((work / "progress.json").read_text(encoding="utf-8"))["rule_blocks"]
    check("a part that repeats recorded rows counts only the new ones", "were recorded before" in out and len(blocks) == len(set(blocks)) == 2
          and all(b.endswith("(1)") for b in blocks), (blocks, out))
    d.rc(*args)
    _, out = d.rc("candidates")
    check("rerun of an unfinished run: what was recorded stays", (work / "rules.json").exists() and "=== DOCUMENT BLOCK ref-1" not in out, out[:600])
    changed = d.cwd / sc["target"].name
    changed.write_bytes(sc["target"].read_bytes() + b"\n%changed\n")
    _, out = d.rc("prep", changed, *args[2:])
    check("another version of an input starts a new run", not (work / "results.json").exists(), out[:600])


def reuse(d, sc):
    """The register of a finished run is taken over for the same reference text, also with another target."""
    other = model.F / "compact" / "manual.pdf"
    rules = json.loads((d.cwd / "work" / "rules.json").read_text(encoding="utf-8"))["rules"]
    work = d.cwd / "work"
    cache = next((d.cwd / ".rule-check" / "_register").glob("*.json"))
    data = json.loads(cache.read_text(encoding="utf-8"))
    loc, words = next((l, t) for l, t in parse_lines(work / "ex" / "ref_long.txt") if len(t.split()) >= 4)
    data["graph"] = {"nodes": [{"id": "param:reused-test", "type": "parameter", "label": "reused test", "attrs": {},
                                "src": {"doc": "ref_long", "loc": loc, "quote": " ".join(words.split()[:4])}}], "edges": []}
    cache.write_text(json.dumps(data), encoding="utf-8")
    check("a TBD that no cached row names is not kept", not data["tbd"], data["tbd"])
    second = model.Driver(d.cwd, sc["key"], None, None, {})
    start = second.run(second.rc("prep", other, "--ref", *sc["refs"], "--profile", sc["profile"], "--no-names"))
    graph = "".join(f.read_text(encoding="utf-8") for f in (d.cwd / ".rule-check" / "manual").glob("graph.jsonl"))
    check("a reused register: its reference graph rows are added to the new graph", "param:reused-test" in graph, second.outputs[0][1])
    now = json.loads((work / "rules.json").read_text(encoding="utf-8"))["rules"]
    code, out = second.rc("finish")
    check("another target, same reference: the register is reused and the reference is not shown",
          "REGISTER REUSED" in second.outputs[0][1] and now == rules and "=== DOCUMENT BLOCK ref-" not in second.seen, second.outputs[0][1])
    check("a reused register: the run finishes, verify passes and the report says so",
          code == 0 and "Rule register REUSED" in (work / "report.md").read_text(encoding="utf-8"), (out, start[-600:]))
    whole = max((r["source"]["quote"] for r in rules), key=len)
    check("a reused register: rule blocks show whole quotes", whole in second.seen, whole)
    for name, extra_args, ref in (("--fresh reads the reference again", ["--fresh"], sc["refs"]), ("another reference is not reused", [], [model.F / "rules.pdf"])):
        _, out = second.rc("prep", other, "--ref", *ref, "--profile", sc["profile"], "--no-names", *extra_args)
        _, first = second.rc("candidates")
        check(name, "REGISTER REUSED" not in out and "=== DOCUMENT BLOCK ref-1" in first, out)


def short_parts(base):
    """source.loc instead of a quote, «@p1:L4» in evidence, one row for several rules."""
    cwd = base / "short"
    cwd.mkdir()
    d = model.Driver(cwd, {}, None, None, {})
    d.rc("prep", model.F / "compact" / "manual.pdf", "--ref", model.F / "rules.pdf", "--profile", "requirements-spec", "--no-names")
    _, out = d.rc("candidates")
    section, located = None, []
    for line in out.split("=== DOCUMENT BLOCK ")[1].splitlines():
        if line.startswith("§ "):
            section = line[2:]
        elif section and re.match(r"L\d+(-\d+)?\| R?\S", line) and not section.endswith("(preamble)"):
            loc, text = line.split("| ", 1)
            located.append((section, f"p1:{loc}", text))
    (s1, l1, t1), (s2, l2, _) = located[1], located[2]
    other = next(sec for sec, _, _ in located if sec != s1)
    rule = lambda i, sec, loc: {"id": i, "source": {"doc": "rules.pdf", "section": sec, "loc": loc}, "type": "x", "keywords": ["x"]}
    for name, rows, why in (("unknown line", [rule("R-900", s1, "p9:L999")], "is no line"), ("wrong section", [rule("R-901", other, l1)], "not in its source.section"),
                            ("two rules on one line", [rule("R-902", s1, l1), rule("R-903", s1, l1)], "two rules on one line")):
        code, out = d.rc("record", "-", part={"rules": rows})
        check(f"source.loc: {name} is rejected", code == 1 and why in out, out)
    code, out = d.rc("record", "-", part={"rules": [rule("R-001", s1, l1), rule("R-002", s2, l2)]})
    saved = json.loads((cwd / "work" / "rules.json").read_text(encoding="utf-8"))["rules"]
    check("source.loc: the script copies the words of the line and its page", code == 0 and t1[:30] in saved[0]["source"]["quote"] and saved[0]["source"]["page"] == 1, (out, saved))
    code, out = d.rc("record", "-", part={"results": {"R-001": {"result": "✅", "evidence": "@p1:L1"}}})
    row = json.loads((cwd / "work" / "results.json").read_text(encoding="utf-8"))["R-001"]
    check("«@p1:L1» becomes the location and the words of the target line", code == 0 and re.match(r"p1:L1 «.+»$", row["evidence"]), (out, row))
    rows = list(parse_lines(cwd / "work" / "ex" / "manual.txt"))
    item = next(i for i in compact.View(rows).items() if i["last"] > i["first"])
    (mid, words), span = rows[item["first"] + 1], item["loc"]
    code, out = d.rc("record", "-", part={"results": {"R-002": {"result": "✅", "evidence": f"@{mid}"}}})
    row = json.loads((cwd / "work" / "results.json").read_text(encoding="utf-8")).get("R-002", {})
    check("«@» takes a line in the middle of a joined paragraph, with exactly its words", code == 0 and row.get("evidence") == f"{mid} «{words}»", (mid, out, row))
    code, out = d.rc("record", "-", part={"results": {"R-002": {"result": "✅", "evidence": f"@{span}"}}})
    row = json.loads((cwd / "work" / "results.json").read_text(encoding="utf-8")).get("R-002", {})
    check("«@» takes a joined range", code == 0 and row.get("evidence", "").startswith(f"{span} «") and words[-20:] in row["evidence"], (span, out, row))
    code, out = d.rc("record", "-", part={"results": {"R-001,R-002": {"result": "✅", "evidence": "p1:L1"}}})
    check("one row for several rules is refused unless ➖", code == 1 and "only for ➖" in out, out)
    code, out = d.rc("record", "-", part={"results": {"R-001–R-002": {"result": "➖", "evidence": "not applicable: test"}}})
    rows = json.loads((cwd / "work" / "results.json").read_text(encoding="utf-8"))
    check("➖ for a run of rules gives each its row", code == 0 and rows["R-001"] == rows["R-002"], (out, rows))


def main():
    Path(sys.argv[1]).mkdir(parents=True, exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix="rc-", dir=sys.argv[1])).resolve()          # always new: nothing has to be cleared
    for name in OLD_REQUESTS:
        sc = model.scenario(name, base)
        if name == "s1":          # with the review document, as scenario 1 runs it
            sc = {**sc, **REVIEW, "extra": {**sc["extra"], "per_person": (REPO / "tests" / "run" / "per_person.md").read_text(encoding="utf-8")}}
        d, requests, _, run = model.new_flow(base / name, sc)
        work = base / name / "work"
        check(f"{name}: run finishes and matrix.py verify passes", run["finished"] and run["verify"], run["tail"][-600:])
        check(f"{name}: at least 40% fewer requests than the old release", len(requests) <= 0.6 * OLD_REQUESTS[name], f"{len(requests)} of {OLD_REQUESTS[name]}")
        check(f"{name}: every output fits one tool result", max(n for _, n, _ in d.log) <= OUTPUT_LIMIT, max(n for _, n, _ in d.log))
        check(f"{name}: no reading plan is cut (it would cost an uncounted read)", "plan cut:" not in d.seen)
        quiet = [o for c, o in d.outputs if c != "candidates"]
        check(f"{name}: record, prep and finish print at most 15 lines", max(len(o.splitlines()) for o in quiet) <= 15, max(quiet, key=lambda o: len(o.splitlines()))[:900])
        shown = {l for c, o in d.outputs if c == "candidates" for l in o.splitlines() if len(l) >= 60}
        again = [l for o in quiet for l in o.splitlines() if l in shown]
        check(f"{name}: no other command repeats what candidates printed", not again, again[:3])
        steps = json.loads((work / "progress.json").read_text(encoding="utf-8"))["steps"]
        import judgement
        check(f"{name}: every mandatory step is recorded as done or skipped", all(s in steps for s in judgement.MANDATORY), [s for s in judgement.MANDATORY if s not in steps])
        blocks = json.loads((work / "progress.json").read_text(encoding="utf-8"))["rule_blocks"]
        check(f"{name}: no rule block is recorded twice", len(blocks) == len(set(blocks)), blocks)
        check(f"{name}: nothing rejected", all(code == 0 for _, _, code in d.log), [x for x in d.log if x[2]])
        results = json.loads((work / "results.json").read_text(encoding="utf-8"))
        tools = json.loads((work / "progress.json").read_text(encoding="utf-8")).get("tools", {})
        check(f"{name}: progress.json counts the calls and characters", tools.get("script_calls") == d.calls and tools.get("read_chars") == d.chars,
              (tools, d.calls, d.chars))
        report = (work / "report.md").read_text(encoding="utf-8")
        check(f"{name}: the report states requests, characters read and instruction bytes",
              all(x in report for x in ("Estimated model requests:", "Characters read through the scripts:", "Instruction text loaded:")))
        if sc.get("reviews"):
            meta = json.loads((work / "ex" / "review.json").read_text(encoding="utf-8"))
            check(f"{name}: every review comment and tracked change is shown", all(c["text"] in d.review_seen for c in meta["comments"])
                  and all(c["text"][:40] in d.review_seen for c in meta["tracked_changes"]), d.review_seen[:600])
            check(f"{name}: the per-person verdicts are in the report and the deliverables",
                  (work / "deliver" / "per_person.md").exists() and "## Review comments" in report)
        if sc["key"]:
            wrong = [i for i, r in sc["key"].items() if results.get(i, {}).get("result") != r["verdict"]]
            check(f"{name}: every rule has the verdict of the answer key", not wrong, wrong)
            check(f"{name}: every deciding target line is in the block of its rule", not d.unshown, d.unshown)
            block = next((o for o in d.seen.split("=== RULE BLOCK")[1:] if re.search(r"^R-004:", o, re.M)), "")
            check(f"{name}: both sides of the planted contradiction are in one rule block",
                  all(any(at.startswith(f"p{p}:L") and "booking session ends" in t for at, t in plan_lines(block)) for p in (3, 142)))
            screens = {s["page"] for s in json.loads((model.F / "long" / "answers.json").read_text(encoding="utf-8"))["screens"]}
            check(f"{name}: every screen page is offered for viewing", screens <= d.viewed, sorted(screens - d.viewed))
        else:
            wrong = [i for i, v in sc["results"].items() if results.get(i, {}).get("result") != v["result"]]
            check(f"{name}: the sample verdicts are recorded unchanged", not wrong, wrong)
            copy = base / name / name          # the scorer reads the work folder under this name
            shutil.copytree(work, copy)
            (base / name / "fixtures").symlink_to(model.F)
            scorer, wanted = FINDINGS[name]
            r = subprocess.run([sys.executable, str(REPO / "tests" / scorer), name], cwd=base / name, capture_output=True, text=True)
            lines = r.stdout.splitlines()
            missed = [w for w in wanted if not any(l.startswith(f"✓ {w}") for l in lines)]
            check(f"{name}: the {len(wanted)} finding checks of {scorer} hold for the rc.py run", not missed, missed)
        if name == "s3":
            rerun(d, sc)
        if name == "long":
            reuse(d, sc)
    short_parts(base)
    import instructions
    check(f"instruction text of every mode and profile is at most {instructions.LIMIT} B", not instructions.over(), instructions.over())
    if failed:
        sys.exit(f"{len(failed)} rc check(s) failed")


if __name__ == "__main__":
    main()
