#!/usr/bin/env python3
"""Code-conformance mode on a small two-language code base with seven planted defects.   score_code.py <outdir>
The verdicts below are hand-written samples: the test measures the index, the deterministic differences and the gates, not a model."""
import json, os, shutil, subprocess, sys, zipfile
from pathlib import Path

os.environ["RULE_CHECK_VERBOSE"] = "1"
REPO = Path(__file__).resolve().parent.parent
FIX = REPO / "tests" / "code"
OUT = Path(sys.argv[1]).resolve() / "code"
results = []


def line(name, got, want):
    results.append(got == want)
    print(f"{'✓' if got == want else '✗'} {name}: {got}/{want}")


def run(work, script, *args):
    return subprocess.run([sys.executable, str(REPO / "scripts" / script), *map(str, args)], cwd=work, capture_output=True, text=True)


def load(name):
    return json.loads((OUT / "work" / name).read_text(encoding="utf-8"))


shutil.rmtree(OUT, ignore_errors=True)
(OUT / "work").mkdir(parents=True)
app = OUT / "app"; shutil.copytree(FIX / "app", app)
(app / "node_modules" / "pkg").mkdir(parents=True, exist_ok=True)
(app / "node_modules" / "pkg" / "index.js").write_text('app.get("/from-node-modules", f)\n')
(OUT / "outside.py").write_text("OUTSIDE_SECRET_LIMIT = 1\n")
(app / "backend" / "link.py").symlink_to(OUT / "outside.py")
marker = OUT / "ran.txt"
(app / "backend" / "conftest.py").write_text(f"open({str(marker)!r}, 'w').write('ran')\n")
shutil.copy(FIX / "rules.json", OUT / "work" / "rules.json")

run(OUT, "progress.py", "start", "work/progress.json", "--mode", "code-conformance")
run(OUT, "code_index.py", "app")
index = load("code_index.json")
paths = [f["path"] for f in index["files"]]
line("index: two languages, no dependency folder, no lock file", (any(p.endswith(".py") for p in paths), any(p.endswith(".ts") for p in paths),
     any("node_modules" in p or "lock" in p for p in paths)), (True, True, False))
line("index: a link out of the folder is not followed", ("backend/link.py" in paths, "OUTSIDE_SECRET" in json.dumps(index)), (False, False))
line("index: nothing of the code base is run", marker.exists(), False)
line("index: unchanged code is not indexed again", "reused" in run(OUT, "code_index.py", "app").stdout, True)

evil = OUT / "evil.zip"
with zipfile.ZipFile(evil, "w") as z:
    z.writestr("ok.py", "x = 1\n"); z.writestr("../escape.py", "y = 2\n")
r = run(OUT, "code_index.py", "evil.zip", "-o", "work/evil_index.json")
line("archive with ../ entry: refused, nothing written outside", (r.returncode != 0, (OUT / "escape.py").exists() or (OUT / "work" / "escape.py").exists()), (True, False))
link = zipfile.ZipInfo("l.py"); link.external_attr = 0o120777 << 16
with zipfile.ZipFile(OUT / "link.zip", "w") as z:
    z.writestr(link, "/etc/passwd")
line("archive holding a link: refused", run(OUT, "code_index.py", "link.zip", "-o", "work/link_index.json").returncode != 0, True)
shutil.make_archive(str(OUT / "good"), "zip", FIX / "app")
r = run(OUT, "code_index.py", "good.zip", "-o", "work/zip_index.json")
line("a normal archive is unpacked next to work/ and indexed", (r.returncode, (OUT / "code_src").is_dir(), (OUT / "work" / "code_src").exists()), (0, True, False))

# ---------------------------------------------------------------- scope and deterministic differences
run(OUT, "code_check.py", "scope", "--rules", "work/rules.json")
scope = load("code_scope.json")
line("scope: the manual rule is not carried to the code", (len(scope["rules"]), [x["id"] for x in scope["excluded"]]), (7, ["R-008"]))
run(OUT, "code_check.py", "trace")
trace = load("code_trace.json")
kinds = {i: sorted({x["kind"] for x in v["issues"]}) for i, v in trace.items() if v["issues"]}
line("wrong constant value found", "param" in kinds.get("R-001", []), True)
line("missing authorisation check found", [x["what"].split(":")[0] for x in trace["R-002"]["issues"] if x["kind"] == "role"], ["approve_booking"])
line("state missing from the enumeration found", [x["what"] for x in trace["R-003"]["issues"] if x["kind"] == "list"][0].split(";")[0].split(", extra")[0], "BookingState: missing ['rejected']")
line("refusal against an allowed exception pointed at", "block" in kinds.get("R-004", []), True)
line("a value that agrees is not reported", kinds.get("R-006", []), [])
line("missing requirement: no candidate that names an export", [c for c in trace["R-005"]["candidates"] if "export" in c["why"] or "csv" in c["why"]], [])


def at(rid, kind):
    return [x["id"] for x in trace[rid]["issues"] if x["kind"] == kind]


def judged(rid, why):
    return {x["id"]: {"verdict": "real", "reason": why} for x in trace[rid]["issues"]}


def ev(path, text):
    rows = (app / path).read_text().splitlines()
    n = next(i for i, l in enumerate(rows, 1) if text in l)
    return {"at": f"{path}:{n}", "quote": text}


verdicts = {
    "R-001": {"result": "❌", "evidence": [ev("backend/app.py", "SESSION_TIMEOUT_MINUTES = 60")], "items": judged("R-001", "60 instead of 30 minutes")},
    "R-002": {"result": "❌", "evidence": [ev("backend/app.py", "def approve_booking(booking_id):")], "items": judged("R-002", "anyone can approve")},
    "R-003": {"result": "⚠️", "evidence": [ev("backend/app.py", "class BookingState(Enum):")], "items": judged("R-003", "rejected is missing")},
    "R-004": {"result": "⛔", "evidence": [ev("backend/app.py", "if credits < MIN_CREDITS:")], "items": judged("R-004", "refused without an exception path")},
    "R-005": {"result": "❌", "searched": ["export", "csv", "backend/", "frontend/src/"]},
    "R-006": {"result": "✅", "evidence": [ev("backend/app.py", "return len(password) >= MIN_PASSWORD_LENGTH")]},
    "R-007": {"result": "✅", "evidence": [ev("frontend/src/form.ts", "Submit booking</button>")]},
}


def record(v, name="part.json"):
    (OUT / name).write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")
    return run(OUT, "code_check.py", "record", name)


line("⛔ without a place or a list of places: rejected", record({"R-004": {"result": "⛔"}}).returncode != 0, True)
line("a quote that is not at the cited line: rejected", record({"R-001": {"result": "✅", "evidence": [{"at": "backend/app.py:1", "quote": "SESSION_TIMEOUT_MINUTES = 30"}]}}).returncode != 0, True)
line("the hand-written verdicts are recorded", record(verdicts).returncode, 0)


def report():
    run(OUT, "code_check.py", "report", "-o", "work/code_report.md")
    return run(OUT, "code_check.py", "verify", "work/code_report.md")


r = report()
line("verify without the reverse step: rejected", (r.returncode != 0, "code-reverse" in r.stdout), (True, True))
run(OUT, "code_check.py", "reverse")
reverse = load("code_reverse.json")
line("undocumented endpoint listed", [x["what"] for x in reverse if x["kind"] == "route"], ["DELETE /admin/wipe"])
r = report()
if r.returncode:
    print(r.stdout[-2000:], r.stderr[-1000:])
line("finished run verifies", r.returncode, 0)
text = (OUT / "work" / "code_report.md").read_text()
order = [l.split("|")[2].strip() for l in text.splitlines() if l.startswith("| R-")]
line("report: contradictions first, then missing", order[:4], ["⛔", "❌", "❌", "❌"])
line("report: the requirement without a test is noted", "Without a test (testsiz): R-006" in text, True)
line("report: static limits and the rule left out are stated", ("Static check only" in text, "R-008 (➖ manual" in text), (True, True))

bad = dict(verdicts["R-001"], result="✅")
record({"R-001": bad})
line("✅ while a difference is judged real: rejected", report().returncode != 0, True)
record({"R-001": verdicts["R-001"]})
res = load("code_results.json"); res["R-002"].pop("items"); (OUT / "work" / "code_results.json").write_text(json.dumps(res))
line("an unjudged difference: rejected", report().returncode != 0, True)
record({"R-002": verdicts["R-002"]})
run(OUT, "progress.py", "step", "work/progress.json", "code-index", "skipped", "--reason", "x")
line("skip of code-index while verdicts cite code: rejected", "rejected" in report().stdout, True)
run(OUT, "progress.py", "step", "work/progress.json", "code-index", "done")
for step in ("code-trace", "code-reverse"):
    run(OUT, "progress.py", "step", "work/progress.json", step, "skipped", "--reason", "x")
    line(f"skip of {step} while outputs need it: rejected", f"«{step}» is rejected" in report().stdout, True)
    run(OUT, "progress.py", "step", "work/progress.json", step, "done")
kept = load("code_results.json")
(OUT / "work" / "code_results.json").write_text("{}")
run(OUT, "progress.py", "step", "work/progress.json", "code-trace", "skipped", "--reason", "x")
line("code-trace skipped with no verdict at all: verify fails", report().returncode != 0, True)
run(OUT, "progress.py", "step", "work/progress.json", "code-trace", "done")
(OUT / "work" / "code_results.json").write_text(json.dumps(kept))

# ---------------------------------------------------------------- one person's part of an earlier report
(OUT / "old_report.md").write_text("""# Rule Check Report
## Findings per person
### Alex
- R-002 approval; FR-4 credits
### Sam
- R-001, R-006
## Coverage Table
| Rule | Source | Result | Evidence |
|---|---|---|---|
| R-007 | requirements | ➖ | process only |
""", encoding="utf-8")
run(OUT, "code_check.py", "scope", "--rules", "work/rules.json", "--report", "old_report.md", "--person", "Alex")
line("scope of one person: only that person's rules, by rule and document ID", [r["id"] for r in load("code_scope.json")["rules"]], ["R-002", "R-004"])
run(OUT, "code_check.py", "trace")
line("scoped trace covers only those rules", sorted(load("code_trace.json")), ["R-002", "R-004"])
run(OUT, "code_check.py", "scope", "--rules", "work/rules.json", "--report", "old_report.md")
line("➖ of the earlier report is not carried over", "R-007" in [x["id"] for x in load("code_scope.json")["excluded"]], True)

# a REAL earlier report of this skill (the per-person file of the review scenario), not one written for this test
for name, want in (("Alice Smith", ["R-001", "R-002", "R-012"]), ("Bob Jones", ["R-013", "R-014", "R-020", "R-024"])):
    run(OUT, "code_check.py", "scope", "--rules", REPO / "tests/run/rules.json", "--report", REPO / "tests/run/per_person.md", "--person", name)
    line(f"person filter on a real per-person file: {name}", [r["id"] for r in load("code_scope.json")["rules"]], want)
(OUT / "ids.md").write_text("## Kim\n- QR-A.1 and UC-2.1\n", encoding="utf-8")
sys.path.insert(0, str(REPO / "scripts"))
import code_scope, re
line("person filter reads dotted document IDs", re.findall(code_scope.ANY_ID, code_scope.part_of((OUT / "ids.md").read_text(), "Kim")), ["QR-A.1", "UC-2.1"])

# ---------------------------------------------------------------- graph: implemented-by, and the update lists the code places
run(OUT, "code_check.py", "scope", "--rules", "work/rules.json")
run(OUT, "code_check.py", "trace")
shutil.copy(FIX / "requirements.md", OUT / "requirements.md")
run(OUT, "extract.py", "requirements.md", "-o", "work/ex")
run(OUT, "doc_profile.py", "work/ex/requirements.txt", "--profile", "requirements-spec", "-o", "work/profile.json")
run(OUT, "graph.py", "build", "--target", "work/ex/requirements.txt")
folder = ".rule-check/requirements"
r = run(OUT, "code_check.py", "link", "--graph", folder)
edges = [json.loads(l) for l in (OUT / folder / "graph.jsonl").read_text().splitlines() if '"implemented-by"' in l]
line("graph: implemented-by edges from the requirement to the code symbol", (r.returncode, any(e["from"] == "FR-1" and e["to"] == "code:backend/app.py:SESSION_TIMEOUT_MINUTES" for e in edges)), (0, True))
r = run(OUT, "graph.py", "check")
line("graph with code links: no integrity error", " 0 error(s)" in r.stdout, True)
(OUT / "requirements.md").write_text((OUT / "requirements.md").read_text().replace("30 minutes", "15 minutes"))
run(OUT, "extract.py", "requirements.md", "-o", "work/ex")
run(OUT, "graph.py", "build", "--target", "work/ex/requirements.txt")
update = (OUT / folder / "update.md").read_text() if (OUT / folder / "update.md").exists() else ""
line("changed requirement: the update lists its code place", ("Code places to check again" in update, "backend/app.py:" in update), (True, True))

print(f"SUMMARY: {'FULL' if all(results) else 'GAPS'} {sum(results)}/{len(results)}")
sys.exit(0 if all(results) else 1)
