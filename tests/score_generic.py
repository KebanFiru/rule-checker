#!/usr/bin/env python3
"""Generalisation test: every general check on THREE document types (CV + job posting, contract + company policy, requirements
specification), each with one planted defect per check, plus profile detection and the gate. Usage: score_generic.py OUTDIR
What it shows: the SCRIPTS put the planted defect on their candidate list (heuristics, on small synthetic documents), and verify requires
a judgement for every candidate. The judgements here are written by the test itself, so it says nothing about how a model judges."""
import json, shutil, subprocess, sys
from pathlib import Path
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts")); sys.path.insert(0, str(REPO / "tests"))
import checks
from docx_mini import build_docx
OUT = Path(sys.argv[1]).resolve(); shutil.rmtree(OUT, ignore_errors=True); OUT.mkdir(parents=True)
tot = []
CORE = "identity,reference,visual,params,self-rules,internal,self-audit"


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


# ---------------------------------------------------------------- the three scenarios
CV = dict(
    profile="cv-resume",
    ref="""
Job posting: backend developer
Every position listed in the CV must state its start and end date.
The application must include the following documents:
- Curriculum vitae
- Cover letter
- Reference list
- Diploma copy
Candidates need at least 3 years of experience.
""", target="""
Curriculum Vitae
Ayşe Demir
E-mail: ayse.demir@example.com
Summary
Developer with 7 years of experience in javascript.
As required by the job posting, I hold a security clearance.
Experience
Backend Developer at Acme, 03/2021 - Present
Intern at Beta, June 2019 - May 2018
I kept the build pipeline, which must be fast.
Education
BSc Computer Engineering, 2014 - 2018
Skills
Built the KPI dashboard with email notifications.
Projects
Documents attached: Curriculum vitae, Cover letter, Diploma copy.
Portfolio review workflow, step 1: the student submits a portfolio.
Step 2: the reviewer approves the portfolio.
The workflow also issues a signed certificate at the end.
Sample record: Mehmet Kaya, invoice date 12.03.2024.
Sample screen: Mehmet Kaya, invoice date 15.03.2024.
""",
    group=("Every position listed in the CV must state its start and end date.", ["Backend Developer", "Intern"]),
    lists=("must include the following documents", ["Curriculum vitae", "Cover letter", "Diploma copy"], "Documents attached", "Reference list"),
    planted={"values": "7 year", "reverse": "security clearance", "terms": "KPI", "vague": "must be fast", "outcomes": "signed certificate", "examples": "Mehmet Kaya",
             "profile:dates": "ends before it starts", "profile:tech-names": "javascript"})

CONTRACT = dict(
    profile="contract-policy",
    ref="""
Company supplier policy
All parties must sign the confidentiality annex.
Every contract shall include the following clauses:
- Confidentiality
- Data protection
- Termination
- Liability
Payments are made within 30 days.
""", target="""
Service Agreement
This agreement is made between the parties named below.
1. Parties
- Provider
- Client
2. Definitions
"Services" means the hosting work described in Article 3.
3. Obligations of the Provider
The Provider shall deliver the services in an appropriate manner.
4. Payment
The Client shall pay within 45 days.
5. Contents
This agreement has these clauses: Confidentiality, Termination, Liability.
6. Notices
In accordance with the supplier policy, invoices are kept for 12 years.
Disputes are settled as described in Article 14.
The SLA report is sent by e-mail and by email.
7. Termination
Exit procedure, step 1: a party submits a notice.
Step 2: the other party approves the exit plan.
The procedure closes when the provider transfers the data and updates the asset register.
8. Confidentiality
Example invoice: Jane Porter, 01.02.2026, 500 EUR.
Example receipt: Jane Porter, 01.02.2026, 550 EUR.
""",
    group=("All parties must sign the confidentiality annex.", ["Provider", "Client"]),
    lists=("include the following clauses", ["Confidentiality", "Termination", "Liability"], "has these clauses", "Data protection"),
    planted={"values": "45 day", "reverse": "invoices are kept", "terms": "SLA", "vague": "appropriate manner", "outcomes": "asset register", "examples": "Jane Porter",
             "profile:defined-terms": "«Services»", "profile:clause-references": "Clause 14"})

SPEC = dict(
    profile="requirements-spec",
    ref="""
Mobility office rules
All staff who access student records must sign in with two factors.
The agreement requires wet signatures from the following:
- Student
- Departmental coordinator
- Host institution
Accounts are locked after 5 failed attempts.
Appeals are answered within 10 days.
""", target="""
Software Requirements Specification
1. Actors
- Student
- Coordinator
- Administrator
2. Use cases
UC-1 Sign in
UC-2 Submit application
3. Functional requirements
FR-1 The system shall store the application.
FR-2 The system shall let all staff sign in with two factors.
FR-3 The system shall lock an account for 30 minutes after 5 failed attempts.
FR-4 Wet signatures are collected from: Student, Departmental coordinator.
4. Quality requirements
QR-G.4 The system shall be available 100% of the time even without internet.
QR-G.5 The system shall respond fast.
5. Screens
The GPA field is exported by e-mail and by email.
6. Process
Step 1: the student submits the application.
Step 2: the coordinator approves it.
Step 3: the system records the decision and updates the registry.
Screen sample: Elif Yilmaz, 02.03.2026.
Table sample: Elif Yilmaz, 05.03.2026.
Appendix B Interim rules
Late applications are accepted for 3 days.
""",
    group=("All staff who access student records must sign in with two factors.", ["Coordinator", "Administrator"]),
    lists=("wet signatures from the following", ["Student", "Departmental coordinator"], "Wet signatures are collected", "Host institution"),
    planted={"values": "30 minute", "reverse": "Late applications", "terms": "GPA", "vague": "respond fast", "outcomes": "updates the registry", "examples": "Elif Yilmaz",
             "profile:quality-requirements": "100% of the time"})

ABSTRACT = ("Label noise lowers accuracy in many small datasets and we measure how strongly it does so with three common loss functions, "
            "two sampling methods and a simple filter that removes suspicious examples before training starts.")

PAPER = dict(
    profile="academic-paper",
    ref="""
Journal author guidelines
All authors must state their affiliation.
Every submission must include the following sections:
- Abstract
- Method
- Limitations
- References
The abstract must not exceed 25 words.
""", target=f"""
A Study of Label Noise
Authors
- Deniz Aksoy
- Mert Can
Abstract
{ABSTRACT}
1 Introduction
This paper studies label noise in small datasets.
As required by the author guidelines, the data are available on request.
2 Related work
Earlier studies examined noisy labels [1] and later ones extended them [4].
Figure 3 shows the accuracy of each model.
3 Method
We trained each model for 40 hours.
The evaluation script must respond fast.
Quality is measured with BLEU on e-mail and email corpora.
Figure 1: Overview of the setup
Figure 2: Noise levels
The setup is shown in Figure 1 and the levels in Figure 2.
4 Results
Our annotation workflow, step 1: a worker submits labels.
Step 2: a reviewer approves the labels.
The workflow finally publishes a cleaned dataset.
Sample entry: Ali Veli, 01.02.2026.
Sample table: Ali Veli, 09.02.2026.
5 Conclusion
Label noise matters.
References
[1] A. Writer, Noisy labels, 2021.
[3] B. Writer, Robust losses, 2022.
""",
    group=("All authors must state their affiliation.", ["Deniz Aksoy", "Mert Can"]),
    lists=("include the following sections", ["Abstract", "Method", "References"], "Abstract", "Limitations"),
    planted={"values": "40 hour", "reverse": "author guidelines", "terms": "BLEU", "vague": "respond fast", "outcomes": "cleaned dataset", "examples": "Ali Veli",
             "profile:float-references": "Figure 3 is cited", "profile:bibliography": "Reference 4 is cited", "profile:abbreviations": "BLEU",
             "profile:venue-format": f"{len(ABSTRACT.split())} words: compare"},
    also=[("profile:bibliography", "Reference 3 is never cited")])

REPORT = dict(
    profile="report-assignment",
    ref="""
Course assignment brief
All group members must sign the declaration.
The report must contain the following sections:
- Introduction
- Method
- Discussion
- References
Submit the report as a PDF of at most 80 words.
""", target="""
Software Engineering course, report submitted by group 4
Student number: 2026001
Group members
- Ece Polat
- Cem Aydin
1 Introduction
As required by the assignment brief, we left out the manager interviews.
We spent 55 hours on the project.
The prototype must be user-friendly.
The REST client was tested with e-mail and email addresses.
2 Findings
Our review process, step 1: a student submits a draft.
Step 2: the tutor approves the draft.
The process ends when the system issues a grade certificate.
Example record: Veli Demir, 03.03.2026.
Example screen: Veli Demir, 07.03.2026.
Pairing helps according to earlier work [1] and [3].
3 Discussion
Pairing reduced defects.
References
[1] C. Writer, Pair programming, 2019.
[2] D. Writer, Code reviews, 2020.
""",
    group=("All group members must sign the declaration.", ["Ece Polat", "Cem Aydin"]),
    lists=("contain the following sections", ["Introduction", "Discussion", "References"], "1 Introduction", "Method"),
    planted={"values": "55 hour", "reverse": "assignment brief", "terms": "REST", "vague": "user-friendly", "outcomes": "grade certificate", "examples": "Veli Demir",
             "profile:required-sections": "sections found", "profile:submission-format": "page count unknown", "profile:citations": "Source 3 is cited"},
    also=[("profile:citations", "Source 2 is never cited")])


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
