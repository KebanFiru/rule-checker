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
    d.rc(*args)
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
    check("another version of an input starts a new run", not (work / "rules.json").exists(), out[:600])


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
    import instructions
    check(f"instruction text of every mode and profile is at most {instructions.LIMIT} B", not instructions.over(), instructions.over())
    if failed:
        sys.exit(f"{len(failed)} rc check(s) failed")


if __name__ == "__main__":
    main()
