#!/usr/bin/env python3
"""A scripted «model» for rc.py: it answers from the TEXT rc.py shows and nothing else, so whatever it cannot find there is a loss.
Used by score_rc.py. Its judgements come from the generated answer key; this measures calls and characters, not judgement."""
import json, re, subprocess, sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
def plan_lines(text):
    """[(location, text)] of the evidence lines of a rule block: `L8| …` under `== p3` (or a `## p3 …` heading) is p3:L8."""
    out, page = [], None
    for l in text.splitlines():
        if m := re.match(r"(?:== |## )p(\d+)\b", l):
            page = m.group(1)
        elif l.startswith("=== "):
            page = None
        elif m := re.match(r"(L\d+|[PT]\w+)\| (.*)$", l):
            out.append((f"p{page}:{m.group(1)}" if page and m.group(1).startswith("L") else m.group(1), m.group(2)))
    return out


CHECK_VERDICT = {"groups": "not-group", "lists": "not-a-set", "values": "not-a-value", "reverse": "not-attribution", "outcomes": "not-an-outcome"}


class Driver:
    def __init__(self, cwd, rules, register=None, results=None, extra=None):
        """rules: the generated answer key {id: {quote, verdict, target, area, kind}}; or a committed sample: register rows + results."""
        self.cwd, self.rules, self.seen, self.calls, self.chars, self.images = Path(cwd), rules, "", 0, 0, 0
        self.log, self.viewed, self.register, self.results, self.context = [], set(), register, results or {}, []
        self.outputs, self.judged, self.records, self.parts = [], set(), 0, []          # (command, output); check keys given a verdict; parts sent
        self.review_seen = ""
        self.unshown = []          # rules whose deciding target line was not in their rule block
        self.extra, self.sent = extra or {}, set()          # extra: the other judgements of a sample, each given when rc.py asks for it

    def rc(self, *args, part=None, chained=False):
        env = dict(__import__("os").environ, RULE_CHECK_SEED="rule-check-test")
        r = subprocess.run([sys.executable, str(REPO / "scripts" / "rc.py"), *map(str, args)], cwd=self.cwd, capture_output=True, text=True,
                           input=json.dumps(part, ensure_ascii=False) if part is not None else None, env=env)
        out = r.stdout + r.stderr
        self.calls += 1; self.chars += len(out); self.seen += out; self.log.append((args[0], len(out), r.returncode))
        self.outputs.append((args[0], out))
        entered = len(out) + (len(json.dumps(part, ensure_ascii=False)) if part is not None else 0)
        if chained:          # «record … && candidates»: one Bash call, one request
            self.context[-1] += entered
        else:
            self.context.append(entered)
        return r.returncode, out

    def register_part(self, out, part):
        """Each sample rule is sent with the block that shows its section or its quote; the classes follow from that."""
        flat = lambda s: "".join(re.findall(r"\w+", s.lower()))
        sections, current = {}, None
        for line in out.splitlines():
            if line.startswith("§ "):
                current = line[2:]; sections[current] = ""
            elif current and "| " in line:
                sections[current] += flat(line.split("| ", 1)[1])
        found = []
        for r in self.register:
            if r["id"] in self.sent:
                continue
            src = r.get("source") or {}
            sec = src.get("section")
            if sec not in sections:
                sec = None if sec and sec.startswith(out.split("(")[1].split(";")[0] + "#") else next((s for s, t in sections.items() if flat(src.get("quote", "?"))[:30] in t), None)
                if sec is None and not (src.get("section") and "#" in src["section"] and src["section"] not in self.extra.get("classes", {})):
                    if src.get("section"):
                        continue
            if sec is None and not src.get("section"):
                continue
            found.append({**r, "source": {**src, "section": src.get("section") or sec}}); self.sent.add(r["id"])
        used = {x["source"]["section"] for x in found}
        samples = self.extra.get("classes", {})
        part["classes"] = {s: samples.get(s) or ({"class": "rule-bearing"} if s in used else {"class": "descriptive-only", "reason": "prose"}) for s in sections}
        if "internal-rules" not in self.sent:          # rules of a section inside the target: sent with the first block
            self.sent.add("internal-rules")
            for r in self.register:
                sec = (r.get("source") or {}).get("section", "")
                if r["id"] not in self.sent and sec.split("#")[0] != out.split("(")[1].split(";")[0] and sec:
                    found.append(r); self.sent.add(r["id"])
                    part["classes"][sec] = samples.get(sec, {"class": "rule-bearing"})
        part["rules"] = found

    def given(self, key, part):
        if key in self.extra and key not in self.sent:
            part[key] = self.extra[key]; self.sent.add(key)

    def answer(self, out):
        """The part for one output (which may show several units), or None when there is nothing more to give."""
        chunks = re.split(r"(?m)^(?==== DOCUMENT BLOCK )", out)
        chunks = [c for c in chunks if c.startswith("=== DOCUMENT BLOCK ")]
        if len(chunks) < 2:
            return self.answer_one(out)
        part = {}
        for chunk in chunks:
            merge(part, self.answer_one(chunk) or {})
        return part or None

    def answer_one(self, out):
        part = {}
        m = re.search(r"=== DOCUMENT BLOCK (\S+) \((\S+);", out)
        if m:
            part["block"] = m.group(1)
            if m.group(1).startswith("ref") and self.register is not None:
                self.register_part(out, part)
            elif m.group(1).startswith("ref"):
                sections = re.findall(r"^§ (.+)$", out, re.M)
                part["classes"] = {s: {"class": "descriptive-only", "reason": "prose"} for s in sections}
                found, section = [], None
                for line in out.splitlines():
                    if line.startswith("§ "):
                        section = line[2:]
                    for rid, r in self.rules.items():
                        if r["quote"] in line:
                            if not r.get("fact") or part["classes"][section]["class"] == "descriptive-only":
                                part["classes"][section] = {"class": "fact" if r.get("fact") else "rule-bearing"}
                            found.append({"id": rid, "source": {"doc": m.group(2) + ".pdf", "section": section, "quote": r["quote"]},
                                          **({"kind": "fact"} if r.get("fact") else {}),
                                          "type": "numeric value", "keywords": [r["area"], r["kind"] if r["kind"] != "attach" else "attachment"]})
                part["rules"] = found
            return part
        if self.register is not None and "the register is empty" in out:
            return {"rules": self.register}
        for key in ("tbd", "internal"):
            self.given(key, part)
        if "--- rules the target declares itself" in out:
            for key in ("self_classes", "self_rules", "self_results"):
                self.given(key, part)
        if "--- rules the target declares itself" in out and "self_classes" not in part:
            part["self_classes"] = {i: {"class": "not-rules", "reason": "ordinary requirements"} for i in re.findall(r'^  \{"id": "([^"]+)"', out, re.M)}
        if "--- own rules without a result" in out:
            self.given("self_results", part)
        m = re.search(r"sections without a class \(classes\): (.+)$", out, re.M)
        if m:
            return {"classes": {s.strip(): self.extra.get("classes", {}).get(s.strip(), {"class": "descriptive-only", "reason": "prose"}) for s in m.group(1).split(",")}}
        for step in re.findall(r"^--- check (\S+):", out, re.M):
            block = out.split(f"--- check {step}:")[1].split("\n---")[0]
            items = re.findall(r"^  (group:.+?) ×\d+ ", block, re.M) if step == "groups" else re.findall(r"^  ((?!no )\S+) \S+: ", block, re.M)
            verdict = CHECK_VERDICT.get(step, "not-applicable")
            part.setdefault("checks", {})[step] = {i: {"verdict": verdict, "note": "looked at the shown place"} for i in items} or {"_review": {"note": "looked"}}
        if "=== RULE BLOCK" in out:
            ids = re.findall(r"^([A-Z]+-\d+)(?: \(fact\))?:", out, re.M)
            res = {}
            if self.register is not None:
                ids = [x["id"] for x in self.register if re.search(rf"^{re.escape(x['id'])}(?: \(fact\))?:", out, re.M)]
                res = {i: self.results.get(i, {"result": "❓", "evidence": "not decidable from the sample"}) for i in ids}
                ids = []
            for i in ids:
                r = self.rules[i]
                loc = next((at for at, t in plan_lines(out.split("=== RULE BLOCK")[1]) if r["target"] and r["target"] in t), None)
                if r["target"] and not loc:
                    self.unshown.append(i)
                if r["verdict"] == "✅":
                    res[i] = {"result": "✅" if loc else "❓", "evidence": f"@{loc}" if loc else f"not shown «{r['target'][:60]}»"}
                else:
                    res[i] = {"result": "❌", "evidence": f"{loc or 'searched ' + r['area'] + ' ' + r['kind']}", "target_loc": loc or "-",
                              "issue": "differs or missing", "fix": f"state: {r['quote']}", "severity": "medium"}
            part["results"] = res
        m = re.search(r"--- graph: .*?add nodes\): (.+)$", out, re.M)
        if m:
            part["gaps"] = {g: "descriptive text, nothing to connect" for g in m.group(1).split(" ; ")}
        if "--- parameter conflicts" in out:
            part["params"] = {c: {"verdict": "false-positive", "note": "different subjects"} for c in re.findall(r"^  (\S+) \[", out.split("--- parameter conflicts")[1].split("\n---")[0], re.M)}
        if "--- review comments" in out:
            self.review_seen = out.split("--- review comments")[1].split("\n--- ")[0]
            self.given("per_person", part)
        if "--- internal consistency" in out:
            part["internal_md"] = self.extra.get("internal_md", "## Internal findings\n- none beyond the rule rows")
            part.setdefault("internal", [])
        if "--- visual pass" in out:
            calls = re.search(r": pages ([\d\- ;]+)$", out.split("--- visual pass")[1], re.M).group(1).split(" ; ")
            self.images += len(calls)
            mapping = re.findall(r"(\d+)→(\d+)", out)
            if mapping:
                pages = {int(a): int(b) for a, b in mapping}
            else:
                pages = {}
                for x in calls:
                    a, _, b = x.partition("-")
                    pages.update({n: n for n in range(int(a), int(b or a) + 1)})
            self.viewed |= set(pages.values())
            part["visual"] = [{"page": n, "checked": True, "method": f"Read {'visual_sheet.pdf' if mapping else 'target'} pages {calls[min(len(calls) - 1, sorted(pages.values()).index(n) // 20)]}", "findings": "no differences: screen against body"} for n in sorted(pages.values())]
        if "=== SELF-AUDIT" in out:
            part["audit"] = {i: {"source": "re-read the cited lines", "note": "unchanged"} for i in re.findall(r"^  (\S+) \[", out.split("=== SELF-AUDIT")[1], re.M)}
        return part or None

    def record(self, pending, then=True):
        """One part for everything judged since the last one, chained with the next candidates."""
        self.records += 1; self.parts.append(pending)
        for step, v in pending.get("checks", {}).items():
            self.judged |= {(step, k) for k in v if k != "_review"}
        code, _ = self.rc("record", "-", part=pending)
        return code, self.rc("candidates", chained=True)[1] if then else ""

    def run(self, first, limit=600, units=6, size=40000):
        """Judge unit by unit; record every `units` units, at `size` characters, before a part would pass 100 check verdicts, or when
        rc.py has nothing new to show."""
        code, out = first[0], self.rc("candidates")[1]
        pending, held, stuck = {}, 0, 0
        while self.calls < limit:
            part = None if "shown and not recorded yet" in out or "run rc.py finish" in out else self.answer(out)
            if part is not None:
                if pending and sum(map(len, pending.get("checks", {}).values())) + sum(map(len, part.get("checks", {}).values())) > 100:
                    code, _ = self.record(pending, then=False); pending, held = {}, 0          # what is on screen is not judged yet
                    stuck = stuck + 1 if code else 0
                merge(pending, part); held += 1
                if held < units and len(json.dumps(pending, ensure_ascii=False)) < size and "(record now:" not in out:
                    out = self.rc("candidates")[1]; continue
            if not pending:
                break
            code, out = self.record(pending); pending, held = {}, 0
            stuck = stuck + 1 if code else 0
            if stuck >= 3:
                break
        return out


def merge(into, part):
    for key, value in part.items():
        if key == "block":
            into.setdefault(key, []).extend(value if isinstance(value, list) else [value])
        elif key == "checks":
            for step, v in value.items():
                into.setdefault(key, {}).setdefault(step, {}).update(v)
        elif isinstance(value, dict):
            into.setdefault(key, {}).update(value)
        elif isinstance(value, list):
            into.setdefault(key, []).extend(value)
        else:
            into[key] = value
