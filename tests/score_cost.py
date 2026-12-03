#!/usr/bin/env python3
"""Cost features: quiet output, reading plan, text-only pages, depth, cache, cost summary.   score_cost.py <outdir>"""
import json, os, shutil, subprocess, sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1]).resolve() / "cost"
sys.path.insert(0, str(REPO / "scripts"))
import visual_inventory

results = []


def line(name, got, want):
    results.append(got == want)
    print(f"{'✓' if got == want else '✗'} {name}: {got}/{want}")


def run(work, script, *args, verbose=False):
    env = {k: v for k, v in os.environ.items() if k != "RULE_CHECK_VERBOSE"}
    return subprocess.run([sys.executable, str(REPO / "scripts" / script), *map(str, args)] + (["--verbose"] if verbose else []),
                          cwd=work, capture_output=True, text=True, env=env)


shutil.rmtree(OUT, ignore_errors=True)
d = OUT / "a"; (d / "work").mkdir(parents=True)
body = "\n\n".join(f"## {n}. Part {n}\nThe session of user {n} ends after {n} minutes of inactivity." for n in range(1, 31))
(d / "target.txt").write_text("# Target\n\n" + body + "\n", encoding="utf-8")
rules = [{"id": f"R-{n:03d}", "source": {"quote": f"rule {n}"}, "keywords": [f"user {n} "], "importance": "high" if n == 1 else "low"}
         for n in range(1, 13)] + [{"id": "R-013", "source": {"quote": "nothing"}, "keywords": ["zebra"], "importance": "low"}]
(d / "work" / "rules.json").write_text(json.dumps({"rules": rules}), encoding="utf-8")
run(d, "progress.py", "start", "work/progress.json", "--depth", "quick")
run(d, "extract.py", "target.txt", "-o", "work/ex")

# quiet output
r = run(d, "search.py", "work/ex/target.txt", "-t", "session")
log = d / "work" / "logs" / "search.txt"
line("long output: at most 10 lines, the rest in a log file", (len(r.stdout.splitlines()) <= 10, log.exists() and len(log.read_text().splitlines()) > 10), (True, True))
line("the summary counts errors and warnings", "errors 0, warnings/notes 0" in r.stdout, True)
line("--verbose shows everything", len(run(d, "search.py", "work/ex/target.txt", "-t", "session", verbose=True).stdout.splitlines()) > 10, True)

# cache
again = run(d, "extract.py", "target.txt", "-o", "work/ex", verbose=True)
line("same document: not extracted again", "not extracted again" in again.stdout, True)
(d / "target.txt").write_text("# Target\n\nChanged.\n" + body + "\n", encoding="utf-8")
changed = run(d, "extract.py", "target.txt", "-o", "work/ex", verbose=True)
line("changed document: extracted again", ("not extracted again" in changed.stdout, "Changed." in (d / "work/ex/target.txt").read_text()), (False, True))
run(d, "id_index.py", "work/ex/target.txt", "-o", "work/id_index.json")
line("same documents: the index is reused", "reused" in run(d, "id_index.py", "work/ex/target.txt", "-o", "work/id_index.json").stdout, True)

# reading plan
run(d, "plan_reads.py", "plan", "work/ex/target.txt", "--rules", "work/rules.json", "-o", "work/read_plan.json")
plan = json.loads((d / "work/read_plan.json").read_text())
covered = {i for g in plan["regions"] for i in g["rules"]}
line("reading plan: every rule has a region or is listed as without a candidate", (len(covered), plan["no_candidate"]), (12, ["R-013"]))
w = [{"id": "R-1", "type": "required content", "source": {"quote": "Every part must name a user."}, "keywords": ["user"]},
     {"id": "R-2", "type": "prohibition", "source": {"quote": "No session part."}, "keywords": ["session"]}]
import plan_reads
got = plan_reads.plan([str(d / "work/ex/target.txt")], w, {})["document_wide"]
line("reading plan: a document-wide rule is searched over the whole text, hits counted", ([x["rule"] for x in got], got[0]["hit_lines"] > 20), (["R-1", "R-2"], True))
line("reading plan: the snippets are smaller than the whole text", plan["read_chars"] < plan["full_text_chars"], True)
r = run(d, "plan_reads.py", "full-page", "work/ex/target.txt", "--page", "1", "--rule", "R-001", "--reason", " ")
line("full-page read without a reason: rejected", r.returncode != 0, True)

# depth
run(d, "matrix.py", "depth", "work/rules.json", "work/results.json")
res = json.loads((d / "work/results.json").read_text())
line("quick: the high rule and the rule nothing matches are judged, the others marked not judged",
     ("R-001" in res, "R-013" in res, sum(v["result"] == "⏭️" for v in res.values())), (False, False, 11))
(d / "part.json").write_text(json.dumps({"R-001": {"result": "⏭️", "evidence": "x"}}), encoding="utf-8")
line("⏭️ cannot be recorded by hand", run(d, "matrix.py", "set-bulk", "work/results.json", "part.json").returncode != 0, True)
(d / "part.json").write_text(json.dumps({"R-001": {"result": "✅", "evidence": "L1"}, "R-013": {"result": "❓", "evidence": "searched zebra"}}), encoding="utf-8")
run(d, "matrix.py", "set-bulk", "work/results.json", "part.json")
cov = run(d, "matrix.py", "coverage", "work/rules.json", "work/results.json", "-o", "work/coverage.md", verbose=True)
report = (d / "work/coverage.md").read_text()
line("report: the depth and what was left out, counted", ("Depth: quick" in report, "11 rule(s) not judged" in report), (True, True))
line("report: cost summary with script calls per step", ("## Cost summary" in report, "| 3 |" in report), (True, True))
import depth
line("full depth: a ⏭️ row is an error", depth.summary(d / "none", rules, {"R-001": {"result": "⏭️"}})[1] != [], True)
line("standard: a text page is skipped, an image page is not", (depth.page_skip(d / "none", {"image_count": 0, "drawing": False}), "standard"), ("", "standard"))
run(d, "progress.py", "start", "work/progress.json", "--depth", "standard")
line("standard: only pages with an image or drawing are looked at",
     (bool(depth.page_skip(d / "work", {"image_count": 0, "drawing": False})), depth.page_skip(d / "work", {"image_count": 2, "drawing": False})), (True, ""))

# visual ranges and text-only pages
line("image reads are ranges that never contain a page that needs no look", visual_inventory.batches([1, 2, 3, 5, 9, 10]), ["1-3", "5", "9-10"])
inv = d / "work/inv.json"
run(d, "visual_inventory.py", "scan", REPO / "tests/fixtures/coverage/target_ui.pdf", "-o", "work/inv.json")
data = json.loads(inv.read_text())
only = set(data["documents"][0]["text_only_pages"])
listed = {p["page"] for p in data["pages"]}
line("text-only pages are not in the list of pages to open", (bool(only), only & listed), (True, set()))
raw, _ = visual_inventory.read_pdf(REPO / "tests/fixtures/coverage/target_ui.pdf")
images = {n for n, r in enumerate(raw, 1) if r["images"]}          # from the PDF itself, not from the inventory
line("a page with an image is never text-only", (len(images) > 0, only & images), (True, set()))
line("target_ui: the pages without anything to look at", sorted(only), [1, 2, 3, 6, 8, 9])

# default (quiet) mode: what the model has to act on survives the 10 lines
q = d
for name, args, need in (("graph build", ["graph.py", "build", "--target", "work/ex/target.txt"], "section blocks to read"),
                         ("graph blocks", ["graph.py", "blocks"], "READ "), ("search -t", ["search.py", "work/ex/target.txt", "-t", "session"], "READ "),
                         ("section scan", ["section_inventory.py", "scan", "work/ex/target.txt", "-o", "work/ref_sections.json"], "READ "),
                         ("visual scan", ["visual_inventory.py", "scan", REPO / "tests/fixtures/coverage/target_ui.pdf", "-o", "work/vi.json"], "Read batches"),
                         ("checks scan", ["checks.py", "scan", "all", "--target", "work/ex/target.txt"], "")):
    r = run(q, args[0], *args[1:])
    full = run(q, args[0], *args[1:], verbose=True).stdout.splitlines()
    ok = len(r.stdout.splitlines()) <= 10 and (need in r.stdout or (need == "READ " and len(full) <= 10) or not need)
    line(f"default output of {name}: at most 10 lines and the next action shown", ok, True)

# depth quick end to end on a finished run: it verifies; a ⏭️ on a selected rule does not
import profiles, param_check, id_index
q = OUT / "quick"; shutil.copytree(Path(sys.argv[2]), q / "s3")
w = q / "s3"
data = json.loads((w / "rules.json").read_text())
for r in data["rules"]:
    r["importance"] = "low"
(w / "rules.json").write_text(json.dumps(data), encoding="utf-8")
state = json.loads((w / "progress.json").read_text()); state["depth"] = "quick"; (w / "progress.json").write_text(json.dumps(state), encoding="utf-8")


def report():
    run(q, "matrix.py", "coverage", "s3/rules.json", "s3/results.json", "-o", "s3/coverage.md")
    (w / "report.md").write_text("# Rule Check Report\n**Target:** target_ui.pdf  **Reference:** ref_policy.pdf, \"Ek B\"\n\n" + (w / "coverage.md").read_text() + "\n" + (w / "internal.md").read_text(), encoding="utf-8")
    return run(q, "matrix.py", "verify", "s3/rules.json", "s3/report.md", verbose=True)


run(q, "matrix.py", "depth", "s3/rules.json", "s3/results.json")
(w / "self_audit.json").unlink()          # a quick run audits what IT judged: plan and record on these results
run(q, "matrix.py", "audit-plan", "s3/rules.json", "s3/results.json")
planned = json.loads((w / "self_audit.json").read_text())["planned"]
line("quick: the self-audit never picks a rule that was not judged",
     [i for i in planned if json.loads((w / "results.json").read_text()).get(i, {}).get("result") == "⏭️"], [])
(q / "audit.json").write_text(json.dumps({i: {"source": "re-read the cited places", "note": "re-checked"} for i in planned}), encoding="utf-8")
run(q, "matrix.py", "audit-record", "s3/rules.json", "s3/results.json", "s3/self_audit.json", "audit.json")
r = report()
skipped = [i for i, v in json.loads((w / "results.json").read_text()).items() if v["result"] == "⏭️"]
if r.returncode:
    print(r.stdout[-3000:], r.stderr[-1500:])
line("quick run: some rules left out, and verify passes", (len(skipped) > 0, r.returncode), (True, 0))
import depth
res = json.loads((w / "results.json").read_text())
want, _ = depth.selected(w, data["rules"])
victim = sorted(i for i in want if i in res)[0]
res[victim] = {"result": "⏭️", "evidence": "x"}; (w / "results.json").write_text(json.dumps(res), encoding="utf-8")
r = report()
line("quick run: ⏭️ on a rule the depth selects fails verify", (r.returncode != 0, "requires a verdict" in r.stdout + r.stderr), (True, True))

# recall: committed evidence of the specification scenario falls inside the lines the plan gives (not counted by definition)
for name, folder, committed in (("specification", Path(sys.argv[3]), REPO / "tests/run/results.json"),):
    from matrix import load_rules
    from id_index import parse_lines
    target = folder / "ex" / "target_srs.txt"
    plan = plan_reads.plan([str(target)], load_rules(folder / "rules.json"), id_index.load_patterns(None, None, None)[0])
    locs = {l for l, _ in parse_lines(target)}
    given = {}
    for g in plan["regions"]:
        for i in g["rules"]:
            given.setdefault(i, set()).update(x.split("\t")[0] for b in g["snippets"] for x in b)
    for x in plan["document_wide"]:
        given[x["rule"]] = {y.split("\t")[0] for b in x["snippets"] for y in b}
    import re
    def lines_of(text):          # "p1:L7" and ranges "p1:L23-33"
        return {f"p{p}:L{n}" for p, a, b in re.findall(r"\bp(\d+):L(\d+)(?:-L?(\d+))?", text) for n in range(int(a), int(b or a) + 1)}
    cited = {i: lines_of(f"{v.get('evidence', '')} {v.get('target_loc', '')}") & locs for i, v in json.loads(committed.read_text()).items()}
    cited = {i: c for i, c in cited.items() if c}
    inside = [i for i, c in cited.items() if c & given.get(i, set())]
    outside = sorted(set(cited) - set(inside))
    print(f"  recall, {name}: {len(inside)}/{len(cited)} rules have a cited line inside their snippets; outside: {outside} (no hit: {sorted(set(outside) & set(plan['no_candidate']))})")
    line(f"recall, {name}: a rule whose evidence is outside the snippets is only one the plan sends to a search", set(outside) <= set(plan["no_candidate"]), True)
    print(f"  plan, {name}: terms found nowhere {plan['terms_absent']}")

# the same for the interface scenario, by page: its evidence names pages, not lines
from matrix import load_rules
import re
folder = Path(sys.argv[2])
rules = load_rules(folder / "rules.json")
plan = plan_reads.plan([str(folder / "ex" / "target_ui.txt")], rules, id_index.load_patterns(None, None, None)[0], param_check.load_concepts(None, profiles.active(folder))[0])
given = {}
for g in plan["regions"]:
    for i in g["rules"]:
        given.setdefault(i, set()).update(int(x.split(":")[0][1:]) for b in g["snippets"] for x in b)
for x in plan["document_wide"]:
    given[x["rule"]] = {int(y.split(":")[0][1:]) for b in x["snippets"] for y in b}
cited = {i: {int(p) for p in re.findall(r"\bp(\d+)\b", f"{v.get('evidence', '')} {v.get('target_loc', '')}")} for i, v in json.loads((folder / "results.json").read_text()).items() if i.startswith("R-")}
total = sum(map(len, cited.values()))
miss = {i: sorted(c - given.get(i, set())) for i, c in cited.items() if c - given.get(i, set())}
print(f"  recall, interface: {total - sum(map(len, miss.values()))}/{total} cited pages are inside the snippets; outside: {miss}; no hit: {plan['no_candidate']}; "
      f"plan {plan['read_chars']} of {plan['full_text_chars']} characters")
line("recall, interface: every cited page is in the snippets of its rule", miss, {})

print(f"SUMMARY: {'FULL' if all(results) else 'GAPS'} {sum(results)}/{len(results)}")
sys.exit(0 if all(results) else 1)
