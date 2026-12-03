#!/usr/bin/env python3
"""Generalisation test: every general check on THREE document types (CV + job posting, contract + company policy, requirements
specification), each with one planted defect per check, plus profile detection and the gate. Usage: score_generic.py OUTDIR
What it shows: the SCRIPTS put the planted defect on their candidate list (heuristics, on small synthetic documents), and verify requires
a judgement for every candidate. The judgements here are written by the test itself, so it says nothing about how a model judges."""
import os; os.environ["RULE_CHECK_VERBOSE"] = "1"          # the assertions read the full output, not the 10-line summary
import json, shutil, subprocess, sys
from pathlib import Path
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts")); sys.path.insert(0, str(REPO / "tests"))
import checks
from docx_mini import build_docx
from generic_scenarios import ABSTRACT, CV, CONTRACT, SPEC, PAPER, REPORT
OUT = Path(sys.argv[1]).resolve(); shutil.rmtree(OUT, ignore_errors=True); OUT.mkdir(parents=True)
tot = []
CORE = "identity,reference,visual,params,self-rules,internal,self-audit,graph"


def line(name, got, want):
    tot.append(got == want); print(("✓" if got == want else "✗"), f"{name}: {got}/{want}")


def run(cwd, script, *args):
    return subprocess.run([sys.executable, str(REPO / "scripts" / script), *args], capture_output=True, text=True, cwd=cwd)


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def J(path):
    return json.loads(path.read_text(encoding="utf-8"))


def docx(path, text):
    build_docx(path, [("p", l) for l in text.strip().splitlines()])


def judge(step, item, sc):
    """The test's judgement of one candidate: the planted ones are findings."""
    text = item["text"]
    fail = {"verdict": "finding", "issue": f"planted defect ({step})", "fix": "correct it", "severity": "medium"}
    if step == "lists":
        cue, have, target_cue, _ = sc["lists"]
        if cue in text:
            loc = next(l for l, t in sc["rows"] if target_cue in t)
            return {"verdict": "compared", "target": {"loc": loc, "items": have}, "result": "❌", "issue": "the target list is incomplete", "fix": "add the missing item"}
        return {"verdict": "not-a-set", "note": "not a closed set"}
    if step == "groups":
        return {"verdict": "expanded", "members": sc["group"][1]} if item.get("rule") == "R-001" else {"verdict": "not-group", "note": "not about a group"}
    want = sc["planted"].get(step)
    if want and want in text:
        return {"verdict": "unsupported", "fix": "cite a real source or remove it"} if step == "reverse" else fail
    other = {"values": "not-a-value", "reverse": "not-attribution", "outcomes": "not-an-outcome"}.get(step, "ok")
    return {"verdict": other, "note": "checked, no problem"}


def build(name, sc):
    w = OUT / name / "work"; w.mkdir(parents=True)
    src = OUT / name / "src"; src.mkdir()
    docx(src / "ref.docx", sc["ref"]); docx(src / "target.docx", sc["target"])
    run(w.parent, "progress.py", "start", "work/progress.json")
    run(w.parent, "extract.py", "src/target.docx", "src/ref.docx", "-o", "work/ex")
    run(w.parent, "doc_profile.py", "work/ex/target.txt", "-o", "work/profile.json")
    run(w.parent, "prefixes.py", "work/ex/target.txt", "work/ex/ref.txt", "-o", "work/prefixes.json")
    quote, members = sc["group"]
    base = {"source": {"doc": "ref.docx", "page": 1, "quote": quote}, "quote": quote}
    rules = [{"id": "R-001", **base}] + [{"id": f"R-00{n}", **base, "parent": "R-001", "member": m} for n, m in enumerate(members, 2)]
    dump(w / "rules.json", {"rules": rules})
    results = {r["id"]: {"result": "✅", "evidence": quote} for r in rules}
    results["R-001"] = {"result": "⚠️", "evidence": quote, "issue": "one member is not covered", "target_loc": "-"}
    results[f"R-00{len(members) + 1}"] = {"result": "❌", "evidence": "nothing in the target about " + members[-1], "issue": "not covered", "fix": "cover this member"}
    dump(w / "results.json", results)
    run(w.parent, "progress.py", "step", "work/progress.json", CORE, "skipped", "--reason", "this scenario tests the general and profile checks")
    sc["rows"] = [tuple(l.split("\t", 1)) for l in (w / "ex/target.txt").read_text(encoding="utf-8").splitlines() if "\t" in l]
    return w


def scan(w):
    return run(w.parent, "checks.py", "scan", "all", "--target", "work/ex/target.txt", "--ref", "work/ex/ref.txt")


def verify(w):
    run(w.parent, "matrix.py", "coverage", "work/rules.json", "work/results.json", "-o", "work/coverage.md")
    (w / "report.md").write_text("# R\n\n" + (w / "coverage.md").read_text(encoding="utf-8"), encoding="utf-8")
    return run(w.parent, "matrix.py", "verify", "work/rules.json", "work/report.md")


for name, sc in (("cv", CV), ("contract", CONTRACT), ("spec", SPEC), ("paper", PAPER), ("report", REPORT)):
    w = build(name, sc)
    chosen = J(w / "profile.json")
    line(f"{name}: profile detected", (chosen["profiles"], chosen["source"]), ([sc["profile"]], "detected"))
    r = scan(w)
    if r.returncode: print(r.stdout, r.stderr)
    found = {c[0]: J(checks.path_of(w, c[0]))["items"] for c in checks.catalogue(w)}
    quote = sc["group"][0]
    line(f"{name} (a) groups: the group rule is a candidate", [i["rule"] for i in found["groups"] if i["text"] == quote and i["rule"] == "R-001"], ["R-001"])
    cue, have, _, missing = sc["lists"]
    cand = [i for i in found["lists"] if cue in i["text"]]
    line(f"{name} (b) lists: the reference set is found with the item the target lacks", bool(cand) and missing in cand[0].get("ref_items", []), True)
    for step, want in sc["planted"].items():
        line(f"{name} {step}: planted defect is a candidate", any(want in i["text"] for i in found[step]), True)
    for step, want in sc.get("also", []):
        line(f"{name} {step}: second planted defect is a candidate ({want})", any(want in i["text"] for i in found[step]), True)
    if "also" in sc:
        line(f"{name}: every check of the run lists a candidate", [s for s, items in found.items() if not items], [])
    if name == "paper":
        line("paper venue-format: the abstract is counted and is over the planted limit",
             (f"{len(ABSTRACT.split())} words: compare" in found["profile:venue-format"][0]["text"], len(ABSTRACT.split()) > 25), (True, True))
        line("paper float-references: only the missing figure is reported", sorted(i["text"] for i in found["profile:float-references"]), ["Figure 3 is cited but does not exist"])
    if name == "report":
        headed = found["profile:required-sections"][0]["text"]
        line("report required sections: the missing one is not among the headings found, and is in the set the brief enumerates",
             ("Method" in headed, "Introduction" in headed, any("Method" in i.get("ref_items", []) for i in found["lists"])), (False, True, True))
        words = len(REPORT["target"].split())
        line("report submission format: the words are counted and are over the brief's limit",
             (f", {words} words: compare" in found["profile:submission-format"][0]["text"], words > 80), (True, True))
    r = verify(w)
    line(f"{name}: unjudged candidates are rejected", (r.returncode != 0, "not judged" in r.stdout), (True, True))
    bad = []
    for step, items in found.items():
        part = {i["id"]: judge(step, i, sc) for i in items}
        if not items:
            part = {"_review": {"note": "read the document: nothing for this check"}}
        dump(w / "part.json", part)
        r = run(w.parent, "checks.py", "verdict", step, "work/part.json")
        if r.returncode: bad.append((step, r.stdout[-400:]))
    line(f"{name}: every verdict accepted", bad, [])
    r = verify(w)
    if r.returncode: print(r.stdout[:1500])
    line(f"{name}: complete run verifies", r.returncode, 0)
    report = (w / "report.md").read_text(encoding="utf-8")
    table = report.split("## Violations")[1]
    wanted = ["lists"] + list(sc["planted"])
    line(f"{name}: every planted check defect is a violation row", [s for s in wanted if f"check {s}" not in table], [])
    line(f"{name} (b): the report prints the element comparison", f"eksik [{missing}]" in report, True)
    line(f"{name}: summary names the profile and every check", (f"- Profiles: {sc['profile']}" in report,
         [c[0] for c in checks.catalogue(w) if f"- Check {c[0]} (" not in report]), (True, []))

# ---------------------------------------------------------------- the gate, on the specification scenario
w = OUT / "spec" / "work"


def case(name, mutate, expect, rejected=True):
    copy = OUT / "case"; shutil.rmtree(copy, ignore_errors=True); shutil.copytree(w.parent, copy)
    mutate(copy / "work")
    r = verify(copy / "work")
    ok = (r.returncode != 0) == rejected and all(x in r.stdout for x in expect)
    line(f"gate: {name}", ok, True)
    if not ok: print(r.stdout[:900])


def change(w, name, fn):
    data = J(w / name); out = fn(data); dump(w / name, data if out is None else out)


def without_sub(w):
    change(w, "rules.json", lambda x: x["rules"].pop() and None); change(w, "results.json", lambda x: x.pop("R-003") and None)


def unknown(result):
    def go(w):
        change(w, "checks/groups.verdicts.json", lambda x: [v.update(verdict="unknown", note="no role list") for v in x.values() if v["verdict"] == "expanded"] and None)
        change(w, "rules.json", lambda x: x.update(rules=x["rules"][:1]))
        change(w, "results.json", lambda x: {"R-001": {**x["R-001"], "result": result, "evidence": "members not found"}})
    return go


def new_group_rule(w):
    change(w, "rules.json", lambda x: x["rules"].append({"id": "R-004", "quote": "Each user must accept the terms.", "source": {"doc": "ref.docx", "quote": "Each user must accept the terms."}}))
    change(w, "results.json", lambda x: x.update({"R-004": {"result": "✅", "evidence": "terms accepted"}}))


def skip(step):
    return lambda w: run(w.parent, "progress.py", "step", "work/progress.json", step, "skipped", "--reason", "no time")


case("a group rule without a sub-rule for a member", without_sub, ["no sub-rule for member «Administrator»"])
case("a parent ✅ over a failing sub-rule", lambda w: change(w, "results.json", lambda x: x["R-001"].update(result="✅")), ["although its sub-rule(s)"])
case("members unknown with the rule ❓ passes, shown as ❓", unknown("❓"), [], rejected=False)
case("members unknown but the rule ✅", unknown("✅"), ["are unknown, so its row is ❓"])
case("a group rule added after the scan", new_group_rule, ["check groups: 1 candidate(s) not judged"])
case("a check that was never scanned", lambda w: (w / "checks/vague.json").unlink(), ["check vague not run"])
case("a profile check that was never scanned", lambda w: (w / "checks/profile-multiplicity.json").unlink(), ["check profile:multiplicity not run"])
case("skip of a check that has candidates", skip("vague"), ["the skip of step «vague» is rejected"])
case("skip of a profile check that has candidates", skip("profile:quality-requirements"), ["the skip of step «profile:quality-requirements» is rejected"])
def group_rule_only(w):
    (w / "checks/groups.json").unlink(); (w / "checks/groups.verdicts.json").unlink()
    change(w, "rules.json", lambda x: x.update(rules=x["rules"][:1])); change(w, "results.json", lambda x: {"R-001": x["R-001"]}); skip("groups")(w)


case("groups skipped, never scanned, while the register has a group rule", group_rule_only, ["the skip of step «groups» is rejected", "speaks of «All staff»"])
case("skip of the profile choice", skip("profile"), ["the skip of step «profile» is rejected"])


def unscanned_skip(w):
    (w / "checks/outcomes.json").unlink(); (w / "checks/outcomes.verdicts.json").unlink(); skip("outcomes")(w)


case("a check skipped with a reason passes", unscanned_skip, [], rejected=False)


def with_model(w):
    unscanned_skip(w); (w.parent / ".rule-check/doc").mkdir(parents=True); (w.parent / ".rule-check/doc/process_model.yaml").write_text("processes: []\n", encoding="utf-8")


case("outcomes skipped although a process model exists", with_model, ["the skip of step «outcomes» is rejected"])
case("a finding without a fix", lambda w: change(w, "checks/vague.verdicts.json", lambda x: [v.pop("fix", None) for v in x.values()] and None), ["a ❌ finding needs a fix"])


def verdict(step, part):
    copy = OUT / "case"; shutil.rmtree(copy, ignore_errors=True); shutil.copytree(w.parent, copy)
    dump(copy / "work/part.json", part)
    return run(copy, "checks.py", "verdict", step, "work/part.json"), copy / "work"


r, _ = verdict("reverse", {"+1": {"loc": "p1:L1", "quote": "Software Requirements Specification", "verdict": "grounded", "ref_loc": "p1", "quote_": ""}})
line("gate: a 'grounded' quote must be in the reference text", (r.returncode != 0, "does not occur in the reference text" in r.stdout), (True, True))
listed = next(i for i in J(w / "checks/lists.json")["items"] if "wet signatures" in i["text"])
r, _ = verdict("lists", {listed["id"]: {"verdict": "compared", "target": {"loc": "p1:L1", "items": ["Host institution board"]}, "accepted": "x"}})
line("gate: a list item that is not at the cited place", (r.returncode != 0, "not at p1:L1" in r.stdout), (True, True))
r, copy = verdict("terms", {"+1": {"loc": "p1:L1", "quote": "Software Requirements Specification", "verdict": "finding", "result": "⚠️", "issue": "title lacks a version"}})
check = verify(copy)
line("gate: an item the model adds becomes a violation row", (r.returncode, check.returncode, "title lacks a version" in (copy / "report.md").read_text(encoding="utf-8")), (0, 0, True))
r = run(w.parent, "checks.py", "verdict", "examples", "work/part.json")

r, copy = verdict("values", {next(i["id"] for i in J(w / "checks/values.json")["items"] if "30 minute" in i["text"]): {"verdict": "unsourced", "fix": "give the source"}})
check = verify(copy)
line("gate: an 'unsourced' value is a violation row with its own wording", (r.returncode, check.returncode, "kaynaksız değer" in (copy / "report.md").read_text(encoding="utf-8")), (0, 0, True))
contact = J(OUT / "cv/work/checks/profile-contact.json")["items"]
line("cv contact: years are not read as a phone number", [i["text"] for i in contact], ["no phone found", "no profile link found"])
import re, profiles
phone = profiles.load("cv-resume")["checks"][1]["require"]["phone"]
line("cv contact: usual phone forms are found", [bool(re.search(phone, s)) for s in ("+90 532 123 45 67", "(0532) 123-45-67", "05321234567", "2014 - 2018", "12.03.2024")], [True, True, True, False, False])
import param_check
tiers = param_check.load_concepts(None, profiles.merged(["requirements-spec"]))[0]
said = lambda s: param_check.bind(s, *param_check.find_values(s)[0][:2], tiers)
line("concepts: the general ones stay active beside a profile's, which are tried first",
     (said("A password needs at least 8 characters."), said("Results arrive within 3 days.")), ("password-length", "duration"))

# ---------------------------------------------------------------- self-audit over the check findings
import math, prefixes, judgement
base = OUT / "contract"


def audit_copy():
    copy = OUT / "audit"; shutil.rmtree(copy, ignore_errors=True); shutil.copytree(base, copy)
    run(copy, "progress.py", "step", "work/progress.json", "self-audit", "done")
    # more dismissed items than ten, so that 10% is more than the minimum of one
    dump(copy / "work/part.json", {f"+{n}": {"loc": loc, "quote": text, "verdict": "ok", "note": "added by the test"} for n, (loc, text) in enumerate(CONTRACT["rows"][:14], 1)})
    run(copy, "checks.py", "verdict", "examples", "work/part.json")
    return copy, copy / "work"


def plan(copy):
    return run(copy, "matrix.py", "audit-plan", "work/rules.json", "work/results.json", "--seed", "test-seed")


def record(copy, ids):
    dump(copy / "work/part.json", {i: {"source": "re-read", "note": "test"} for i in ids})
    return run(copy, "matrix.py", "audit-record", "work/rules.json", "work/results.json", "work/self_audit.json", "work/part.json")


copy, w = audit_copy()
r = plan(copy)
if r.returncode: print(r.stdout, r.stderr)
planned = J(w / "self_audit.json")["planned"]
judged = {k: (step, v) for step, *_ in checks.catalogue(w) for k, v in J(checks.path_of(w, step, True)).items() if k != "_review"}
bad = {k for k, (step, v) in judged.items() if v["verdict"] in ("finding", "unsupported") or step == "lists" and v["verdict"] == "compared"}
cleared = set(judged) - bad
line("self-audit: every check finding is planned", (len(bad) > 5, sorted(bad - set(planned))), (True, []))
line("self-audit: 10% of the dismissed check items are planned, sampled on their own", (len(cleared & set(planned)), len(cleared) > 10), (math.ceil(len(cleared) / 10 - 1e-9), True))
line("self-audit: rule rows are still planned", [i for i in ("R-001", "R-003") if i not in planned], [])
labels = [l.split()[1].strip("[]") for l in r.stdout.splitlines() if "[CK-" in l]
record(copy, [i for i in planned if i not in bad] + labels)
v = verify(w)
if v.returncode: print(v.stdout[:900])
line("self-audit: recorded by item id or CK-n, the report verifies and counts the check items",
     (v.returncode, len(labels), f"of the planned rows {len(set(planned) & set(judged))} are check items" in (w / "report.md").read_text(encoding="utf-8")), (0, len(bad), True))
one = sorted(i for i in bad if judged[i][0] == "vague")[0]
change(w, "checks/vague.verdicts.json", lambda x: x[one].update(severity="high"))
v = verify(w)
line("self-audit: a check verdict edited afterwards is rejected", (v.returncode != 0, f"{one} changed after it was re-checked" in v.stdout), (True, True))
copy, w = audit_copy(); plan(copy); record(copy, J(w / "self_audit.json")["planned"])
spare = sorted(i for i in cleared - set(J(w / "self_audit.json")["planned"]) if judged[i][0] == "vague" or judged[i][0] == "terms")[0]
change(w, f"checks/{judged[spare][0]}.verdicts.json", lambda x: x.update({spare: {"verdict": "finding", "issue": "found later", "fix": "fix it"}}))
v = verify(w)
line("self-audit: a finding made after the plan has to be re-checked too", (v.returncode != 0, f"{spare} not re-checked" in v.stdout), (True, True))
copy, w = audit_copy()
change(w, "checks/vague.verdicts.json", lambda x: x.pop(one) and None)
r = plan(copy)
line("self-audit: not planned (and no seed drawn) while a candidate is unjudged",
     (r.returncode != 0, "not scanned or judged" in r.stderr, "audit_seed" in J(w / "progress.json"), (w / "self_audit.json").exists()), (True, True, False, False))
copy, w = audit_copy()
dump(w / "params.json", {"conflicts": [{"id": "P:payment:time", "places": ["target p1"]}, {"id": "P:fee:money", "places": []}]})
dump(w / "param_verdicts.json", {"P:payment:time": {"verdict": "false-positive", "note": "n"}, "P:fee:money": {"verdict": "real", "note": "n"}})
pool = [r["id"] for r, _ in checks.evaluate(w, J(w / "rules.json")["rules"], J(w / "results.json"), judgement.Own(prefixes.load(w)[0]))["audit"] if r["id"].startswith("P:")]
line("self-audit: a parameter conflict judged false-positive joins the dismissed pool", pool, ["P:payment:time"])

# ---------------------------------------------------------------- profile choice
m = OUT / "mixed"; m.mkdir()
docx(m / "note.docx", "Weekly note\nWe met on Monday and discussed the parking plan.\nNobody objected.")
docx(m / "both.docx", "Introduction\nAbstract\nReferences\nDefinitions\nConfidentiality\nThis agreement is a course assignment for the parties.")
run(m, "extract.py", "note.docx", "both.docx", "-o", "ex")
for stem in ("note", "both"):
    r = run(m, "doc_profile.py", f"ex/{stem}.txt", "-o", f"{stem}/profile.json")
    line(f"profile: an unclear document falls back to generic ({stem})", (J(m / stem / "profile.json")["profiles"], J(m / stem / "profile.json")["source"]), (["generic"], "fallback"))
run(m, "doc_profile.py", "ex/note.txt", "--profile", "contract-policy,cv-resume", "-o", "user/profile.json")
line("profile: the user's choice wins and profiles combine", (J(m / "user/profile.json")["source"], [c[0] for c in checks.catalogue(m / "user") if c[0] in ("profile:dates", "profile:obligations")]),
     ("user", ["profile:obligations", "profile:dates"]))
w = OUT / "cv" / "work"
(w / "param_concepts.local.json").write_text(json.dumps({"concepts": {"clearance": ["clearance"]}}), encoding="utf-8")
run(w.parent, "param_check.py", "scan", "--target", "work/ex/target.txt", "--ref", "work/ex/ref.txt", "-o", "work/params.json")
line("concepts: the model's own are read automatically and recorded", J(w / "params.json")["added_concepts"], ["clearance"])

# ---------------------------------------------------------------- nothing type-specific outside the profiles
r = subprocess.run([sys.executable, str(REPO / "tests/check_generic_text.py")], capture_output=True, text=True)
print(r.stdout.strip())
line("core files carry no document-specific constants", r.returncode, 0)
print(f"\nSUMMARY: {'FULL' if all(tot) else 'GAPS'} {sum(tot)}/{len(tot)}")
