#!/usr/bin/env python3
"""Requests and characters of the old flow (one script call at a time, SKILL.md of commit d414f51) against the rc.py flow,
by replaying both on the same documents with the same judgements. Counting rules: tests/README.md «Cost model».
usage: request_model.py WORKDIR --old TREE [long] [s3] [s1]     prints one table and writes WORKDIR/request_model.json
  TREE: the old release, so that neither its scripts nor its step files are today's:  git archive d414f51 scripts reference templates SKILL.md | tar -x -C TREE
Script calls, their output and the files read are measured; which of them share one request follows the stated rules."""
import json, os, re, shutil, subprocess, sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tests")); sys.path.insert(0, str(REPO / "scripts"))
from rc_driver import Driver, CHECK_VERDICT
import instructions

F = REPO / "tests" / "fixtures"
OLD_STEPS = ["pitfalls.md", "steps/e-environment.md", "steps/0-identify.md", "PROFILE", "steps/g-graph.md", "steps/1-rule-register.md",
             "steps/c-checks.md", "steps/2-deterministic.md", "steps/3-traceability.md+steps/3-verdicts.md",
             "steps/4-internal.md+steps/4-self-rules.md", "steps/5-visual.md", "steps/6b-self-audit.md", "steps/7-report.md"]
TREE = REPO          # the old release (--old)


def sample(folder, name, default=None):
    p = REPO / "tests" / folder / name
    if not p.exists():
        return default
    return p.read_text(encoding="utf-8") if p.suffix == ".md" else json.loads(p.read_text(encoding="utf-8"))


def scenario(name, base):
    if name == "long":
        key = json.loads((F / "long" / "answers.json").read_text(encoding="utf-8"))["rules"]
        return {"target": F / "long" / "target_long.pdf", "refs": [F / "long" / "ref_long.pdf"], "names": None, "key": key, "profile": "generic"}
    if name == "s3":
        s = REPO / "tests" / "run3"
        return {"target": F / "coverage" / "target_ui.pdf", "refs": [F / "coverage" / "ref_policy.pdf"], "names": ["Ek B"], "key": None, "profile": "requirements-spec",
                "register": sample("run3", "rules.json")["rules"], "results": sample("run3", "part_01.json"),
                "extra": {"classes": sample("run3", "classes.json"), "tbd": sample("run3", "tbd.json"), "internal": sample("run3", "internal.json"),
                          "internal_md": sample("run3", "internal.md"), "self_classes": sample("run3", "self_classes.json"),
                          "self_rules": sample("run3", "self_rules.json")["rules"], "self_results": sample("run3", "self_part.json")}}
    s = REPO / "tests" / "run"
    results = {**json.loads((s / "part_01.json").read_text(encoding="utf-8")), **json.loads((s / "part_02.json").read_text(encoding="utf-8"))}
    return {"target": F / "target_srs.pdf", "refs": [F / "rules.pdf"], "names": None, "key": None, "profile": "requirements-spec",
            "register": sample("run", "rules.json")["rules"], "results": results,
            "extra": {"internal": sample("run", "internal.json"), "internal_md": sample("run", "internal.md")}}


class Old:
    """requests: [characters that entered the context with it]."""

    def __init__(self, cwd, sc):
        self.cwd, self.sc, self.requests, self.instructions, self.images = Path(cwd), sc, [], len((TREE / "SKILL.md").read_bytes()), 0

    def request(self, chars):
        self.requests.append(chars)

    def step_files(self, profile):
        for group in OLD_STEPS:
            files = [TREE / "reference" / "profiles" / f"{profile}.md"] if group == "PROFILE" else [TREE / "reference" / f for f in group.split("+")]
            n = sum(len(f.read_bytes()) for f in files)
            self.instructions += n; self.request(n)

    def sh(self, *commands, wrote=0):
        """One Bash call with the commands chained; the logs it says to read are read together in one further request."""
        out = ""
        for script, *args in commands:
            r = subprocess.run([sys.executable, str(TREE / "scripts" / script), *map(str, args)], cwd=self.cwd, capture_output=True, text=True,
                               env={**os.environ, "RULE_CHECK_SEED": "rule-check-test"})
            out += r.stdout + r.stderr
        self.request(len(out) + wrote)
        logs = [self.cwd / l for l in re.findall(r"READ (\S+) before going on", out)]
        read = sum(len(l.read_text(encoding="utf-8")) for l in logs if l.exists())
        if read:
            self.request(read)
        return out

    def part(self, name, data):
        p = self.cwd / "work" / name
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return p, len(p.read_text(encoding="utf-8"))

    def run(self):
        import visual_inventory, checks
        from id_index import parse_lines
        sc, w = self.sc, self.cwd / "work"
        w.mkdir(parents=True)
        self.step_files(sc["profile"])
        self.sh(("progress.py", "start", "work/progress.json"), ("env_check.py", "--json", "work/env.json"))
        stems = [sc["target"].stem] + [r.stem for r in sc["refs"]]
        t, refs = f"work/ex/{stems[0]}.txt", [f"work/ex/{s}.txt" for s in stems[1:]]
        self.sh(("extract.py", sc["target"], *sc["refs"], "--tables", "-o", "work/ex"), ("doc_profile.py", t, "--profile", sc["profile"], "-o", "work/profile.json"),
                ("prefixes.py", t, *refs, "-o", "work/prefixes.json"))
        identity = [("section_inventory.py", "identity", "--target", t, "--files", *sc["refs"], "--names", *sc["names"], "-o", "work/doc_identity.json")] if sc["names"] else \
                   [("progress.py", "step", "work/progress.json", "identity", "skipped", "--reason", "the user named no document")]
        self.sh(*identity)
        # graph: build, then per block: print it, read the sections it names, add the part
        self.sh(("graph.py", "build", "--target", t, "--ref", *refs, "--work", "work"))
        meta = json.loads(next(self.cwd.glob(".rule-check/*/graph_meta.json")).read_text(encoding="utf-8"))
        import graph_checks
        spans = {s["id"]: s for s in meta["sections"]}
        text = {s: {loc: i for i, (loc, _) in enumerate(parse_lines(self.cwd / f"work/ex/{s}.txt"))} for s in stems}
        rows = {s: list(parse_lines(self.cwd / f"work/ex/{s}.txt")) for s in stems}
        read_lines = set()
        for n, ids in graph_checks.open_blocks(meta).items():
            self.sh(("graph.py", "blocks", "--block", n))
            chars = 0
            for sid in ids:
                s = spans[sid]
                for i in range(text[s["doc"]].get(s["start"], 0), text[s["doc"]].get(s["end"], -1) + 1):
                    if (s["doc"], i) not in read_lines:
                        read_lines.add((s["doc"], i)); chars += len(rows[s["doc"]][i][1]) + len(rows[s["doc"]][i][0]) + 1
            self.request(chars)
            part, size = self.part("graph_part.json", {"nodes": [], "edges": []})
            self.sh(("graph.py", "add", part, "--work", "work", "--block", n), wrote=size)
        # register
        self.sh(("section_inventory.py", "scan", *refs, "-o", "work/ref_sections.json"))
        sections = json.loads((w / "ref_sections.json").read_text(encoding="utf-8"))["sections"]
        if sc["key"]:
            register = [{"id": i, "source": {"doc": sc["refs"][0].name, "section": sections[0]["id"], "quote": r["quote"]}, "type": "numeric value",
                         "keywords": [r["area"], r["kind"]]} for i, r in sc["key"].items()]
        else:
            register = sc["register"]
        _, size = self.part("rules.json", {"rules": register})
        classes, more = self.part("classes.json", {s["id"]: {"class": "descriptive-only", "reason": "prose"} for s in sections})
        self.sh(("section_inventory.py", "classify", "work/ref_sections.json", classes), wrote=size + more)
        # checks and deterministic pass
        self.sh(("checks.py", "scan", "all", "--target", t, "--ref", *refs, "--work", "work"))
        self.verdicts(("groups",))
        self.sh(("id_index.py", t, "-o", "work/id_index.json"), ("xref_check.py", t, "--numbers", "--also-numbers", *refs, "-o", "work/xref_report.md"),
                ("param_check.py", "scan", "--target", t, "--ref", *refs, "-o", "work/params.json"), ("self_rules.py", "scan", t, "-o", "work/self_sections.json"))
        conflicts = json.loads((w / "params.json").read_text(encoding="utf-8")).get("conflicts", [])
        if conflicts:
            part, size = self.part("param_part.json", {c["id"]: {"verdict": "false-positive", "note": "different subjects"} for c in conflicts})
            self.sh(("param_check.py", "verdict", "work/param_verdicts.json", part), wrote=size)
        # traceability in blocks of 20
        for start in range(0, len(register), 20):
            block = register[start:start + 20]
            _, size = self.part("rules_block.json", {"rules": block})
            self.sh(("plan_reads.py", "plan", t, "--rules", "work/rules_block.json"), wrote=size)
            self.request(len((w / "read_plan.md").read_text(encoding="utf-8")))          # SKILL.md: read the plan, then judge
            res = {r["id"]: self.result(r["id"]) for r in block}
            part, size = self.part("part.json", res)
            self.sh(("matrix.py", "set-bulk", "work/results.json", part), ("matrix.py", "status", "work/rules.json", "work/results.json"), wrote=size)
        self.verdicts(("lists", "values", "reverse", "terms", "vague", "outcomes", "examples"))
        # internal and own rules
        cands = json.loads((w / "self_sections.json").read_text(encoding="utf-8")).get("candidates", [])
        part, size = self.part("self_classes.json", {c["id"]: {"class": "not-rules", "reason": "sample"} for c in cands if "id" in c})
        self.sh(("self_rules.py", "classify", "work/self_sections.json", part), wrote=size)
        # visual: all page ranges read in one message
        self.sh(("visual_inventory.py", "scan", sc["target"], "-o", "work/visual_inventory.json"))
        log = json.loads((w / "visual_log.json").read_text(encoding="utf-8")) if (w / "visual_log.json").exists() else []
        pages = [int(r["page"]) for r in log if r.get("checked") is not True and not r.get("skipped_reason")]
        if pages:
            self.images += len(visual_inventory.batches(pages)); self.request(0)
            part, size = self.part("visual_part.json", [{"page": p, "checked": True, "method": "Read pages", "findings": "no differences: screen against body"} for p in pages])
            self.sh(("visual_inventory.py", "record", "work/visual_log.json", part), wrote=size)
        self.sh(("graph.py", "check", "--work", "work"))
        gaps = json.loads((w / "graph_check.json").read_text(encoding="utf-8")).get("gaps", {})
        if gaps:
            part, size = self.part("gaps.json", {g: "descriptive text, nothing to connect" for g in gaps})
            self.sh(("graph.py", "justify", part, "--work", "work"), ("graph.py", "check", "--work", "work"), wrote=size)
        # self-audit, report
        self.sh(("matrix.py", "audit-plan", "work/rules.json", "work/results.json"))
        audit = json.loads((w / "self_audit.json").read_text(encoding="utf-8")) if (w / "self_audit.json").exists() else {"planned": []}
        part, size = self.part("audit_part.json", {i: {"source": "re-read the cited lines", "note": "unchanged"} for i in audit["planned"]})
        self.sh(("matrix.py", "audit-record", "work/rules.json", "work/results.json", "work/self_audit.json", part), wrote=size)
        self.sh(("matrix.py", "coverage", "work/rules.json", "work/results.json", "-o", "work/coverage.md", "--env", "work/env.json"))
        template = len((TREE / "templates" / "report.md").read_bytes())
        self.instructions += template; self.request(template)
        report = "# Rule Check Report\n\n" + (w / "coverage.md").read_text(encoding="utf-8")
        (w / "report.md").write_text(report, encoding="utf-8")
        self.sh(("matrix.py", "verify", "work/rules.json", "work/report.md"), wrote=400)
        return self

    def result(self, rid):
        if self.sc["key"]:
            r = self.sc["key"][rid]
            return {"result": r["verdict"], "evidence": "p1:L1 " + r["target"][:60], **({"issue": "differs", "fix": r["quote"], "severity": "medium", "target_loc": "-"} if r["verdict"] == "❌" else {})}
        return self.sc["results"].get(rid, {"result": "❓", "evidence": "not decidable from the sample"})

    def verdicts(self, steps):
        import checks
        commands, wrote = [], 0
        for step in steps:
            path = self.cwd / "work" / "checks" / f"{step}.json"
            if not path.exists():
                continue
            items = json.loads(path.read_text(encoding="utf-8")).get("items", [])
            part, size = self.part(f"check_{step}.json", {x["id"]: {"verdict": CHECK_VERDICT.get(step, "not-applicable"), "note": "looked at the shown place"} for x in items}
                                   or {"_review": {"note": "looked"}})
            commands.append(("checks.py", "verdict", step, part, "--work", "work")); wrote += size
        if commands:
            self.sh(*commands, wrote=wrote)


def new_flow(cwd, sc):
    cwd.mkdir(parents=True)
    d = Driver(cwd, sc["key"] or {}, sc.get("register"), sc.get("results"), sc.get("extra"))
    args = ["prep", sc["target"], "--ref", *sc["refs"], "--profile", sc["profile"], *(["--names", *sc["names"]] if sc["names"] else ["--no-names"])]
    last = d.run(d.rc(*args))
    code, out = d.rc("finish")
    profile = len((REPO / "reference" / "profiles" / f"{sc['profile']}.md").read_bytes())
    requests = [profile] + d.context + ([0] if d.images else [])          # profile file; each rc.py call; the one message that reads the pages
    return d, requests, instructions.loaded("document", sc["profile"]), {"finished": "run rc.py finish" in last, "verify": code == 0, "unshown": d.unshown, "tail": out[-1500:]}


def figures(requests, instructions, images):
    """context_sum: what is in the context at each request, added up (SKILL.md is not counted on either side)."""
    seen, summed = 0, 0
    for chars in requests:
        seen += chars; summed += seen
    return {"requests": len(requests), "chars_read": sum(requests), "instruction_bytes": instructions, "image_reads": images, "context_sum": summed}


def main():
    global TREE
    base = Path(sys.argv[1]).resolve()
    if sys.argv[2:3] != ["--old"]:
        sys.exit(__doc__)
    TREE = Path(sys.argv[3]).resolve()
    names = sys.argv[4:] or ["s1", "s3", "long"]
    table = {}
    for name in names:
        shutil.rmtree(base / name, ignore_errors=True)
        sc = scenario(name, base)
        old = Old(base / name / "old", sc).run()
        d, requests, instructions, state = new_flow(base / name / "new", sc)
        table[name] = {"before": figures(old.requests, old.instructions, old.images), "after": figures(requests, instructions, d.images), "new_run": state}
    (base / "request_model.json").write_text(json.dumps(table, ensure_ascii=False, indent=1), encoding="utf-8")
    print("scenario  requests before→after   chars read before→after   instruction bytes   image reads   Σ context")
    for name, t in table.items():
        a, b = t["before"], t["after"]
        print(f"{name:8}  {a['requests']:4} → {b['requests']:3} (-{100 - 100 * b['requests'] // a['requests']}%)   {a['chars_read']:8} → {b['chars_read']:8}   "
              f"{a['instruction_bytes']:6} → {b['instruction_bytes']:6}   {a['image_reads']:3} → {b['image_reads']}   {a['context_sum']:9} → {b['context_sum']:9}   verify={t['new_run']['verify']}")
        if t["new_run"]["unshown"]:
            print("  deciding line not in the rule block:", " ".join(t["new_run"]["unshown"]))
        if not t["new_run"]["verify"]:
            print(t["new_run"]["tail"])


if __name__ == "__main__":
    main()
