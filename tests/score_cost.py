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
line("reading plan: a document-wide rule is not narrowed to a region", plan_reads.plan([str(d / "work/ex/target.txt")], w, {})["whole_text"], ["R-1", "R-2"])
line("reading plan: the snippets are smaller than the whole text", sum(g["snippet_chars"] for g in plan["regions"]) < plan["full_text_chars"], True)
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
images = {p["page"] for p in data["pages"] if p.get("image_count") or p.get("drawing")}
line("a page with an image or drawing is never text-only", only & images, set())

print(f"SUMMARY: {'FULL' if all(results) else 'GAPS'} {sum(results)}/{len(results)}")
sys.exit(0 if all(results) else 1)
