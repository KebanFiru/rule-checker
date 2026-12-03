#!/usr/bin/env python3
"""Code-conformance mode: does a code base meet the rules of a document, and what does it do that no rule asks for? Static only.

  code_check.py scope --rules work/rules.json [--report old_report.md] [--person NAME] [--only R-1,R-2] [--sections s1,s2] [--ids <document ID,…>]
  code_check.py trace                              candidates and differences per rule -> work/code_trace.md
  code_check.py record part.json                   verdicts: {"R-001": {"result": "⛔", "evidence": [{"at": "a.py:7", "quote": "…"}],
                                                   "searched": [], "note": "", "items": {"param@a.py:7": {"verdict": "real", "reason": "…"}}}}
  code_check.py reverse                            routes, screens and rule-bearing functions no verdict reaches -> work/code_reverse.md
  code_check.py report -o work/code_report.md
  code_check.py verify work/code_report.md
  code_check.py link --graph .rule-check/<document>   implemented-by edges: requirement -> code symbol
"""
import argparse, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import code_scope, code_trace, cost, progress

VALID = ["⛔", "❌", "⚠️", "❓", "✅", "➖"]          # also the order of the matrix
NEEDS_PLACE = ("✅", "⚠️", "⛔")
STEPS = ("code-index", "code-trace", "code-reverse")          # mandatory in this mode; skip names of progress.py


def read(work, name, default=None):
    p = Path(work) / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def write(work, name, data):
    (Path(work) / name).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def need(work, name, how):
    data = read(work, name)
    if data is None:
        sys.exit(f"{work}/{name} is missing: run {how}")
    return data


def sym(v):
    s = str((v or {}).get("result", "")).replace("️", "")
    return next((x for x in VALID if x.replace("️", "") == s), "")


def place(at):
    m = re.fullmatch(r"(.+):(\d+)", str(at).strip())
    return (m.group(1), int(m.group(2))) if m else (None, 0)


def squeeze(s):
    return " ".join(str(s).split())


def check_row(rid, v, code):
    """Errors of one verdict: result, quoted places that really say it, and where one looked."""
    out = []
    s = sym(v)
    if not s:
        return [f"{rid}: invalid result {v.get('result')!r} ({' '.join(VALID)})"]
    for e in v.get("evidence") or []:
        path, line = place(e.get("at"))
        quote = squeeze(e.get("quote", ""))
        near = squeeze(" ".join(code.lines(path)[max(0, line - 2):line + 2])) if path else ""
        if not quote or quote not in near:
            out.append(f"{rid}: the quote is not at {e.get('at')!r}")
    if s in NEEDS_PLACE and not v.get("evidence"):
        out.append(f"{rid}: {s} needs file:line evidence")
    if s in ("❌", "⛔") and not (v.get("evidence") or v.get("searched")):
        out.append(f"{rid}: {s} needs file:line or the list of places looked at (searched)")
    if s in ("❓", "➖") and not str(v.get("note", "")).strip():
        out.append(f"{rid}: {s} needs a note (why)")
    return out


def cmd_scope(a):
    split = lambda x: [i.strip() for i in x.split(",") if i.strip()] if x else None
    data = code_scope.select(a.rules, a.report, a.person, split(a.only), split(a.sections), split(a.ids))
    write(a.work, "code_scope.json", data)
    print(f"scope: {len(data['rules'])} rule(s) in, {len(data['excluded'])} left out ({'; '.join(data['filters']) or 'no filter'})")
    for x in data["excluded"]:
        print(f"  left out {x['id']}: {x['why']}")


def cmd_trace(a):
    scope = need(a.work, "code_scope.json", "code_check.py scope")
    out = code_trace.trace(scope["rules"], need(a.work, "code_index.json", "code_index.py <code>"))
    write(a.work, "code_trace.json", out)
    md = ["# Candidates per rule (read them in the code, then judge; no candidate is not an absence)"]
    for r in scope["rules"]:
        x = out[r["id"]]
        md += ["", f"## {r['id']}  {code_trace.quote_of(r)}"] + [f"- NOTE: {n}" for n in x["notes"]]
        md += [f"- DIFFERENCE {i['id']}: {i['what']}  |  {i['text']}" for i in x["issues"]]
        md += [f"- {c['file']}:{c['line']} ({c['why']})  {c['text']}" for c in x["candidates"]] or ["- no candidate; searched: " + ", ".join(x["searched"])]
    (Path(a.work) / "code_trace.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    n = sum(len(x["issues"]) for x in out.values())
    print(f"{len(out)} rule(s) traced, {n} difference(s) to judge -> {a.work}/code_trace.md")
    print(f"READ {a.work}/code_trace.md before recording verdicts")


def cmd_record(a):
    code = code_trace.Code(need(a.work, "code_index.json", "code_index.py <code>"))
    in_scope = {r["id"] for r in need(a.work, "code_scope.json", "code_check.py scope")["rules"]}
    res = read(a.work, "code_results.json", {})
    bad = []
    for rid, v in json.loads(Path(a.part).read_text(encoding="utf-8")).items():
        errors = [f"{rid}: not in scope"] if rid not in in_scope else check_row(rid, v, code)
        bad += errors
        if not errors:
            res[rid] = v
    write(a.work, "code_results.json", res)
    print(f"{len(res)}/{len(in_scope)} rules recorded")
    if bad:
        print("REJECTED:\n  " + "\n  ".join(bad)); sys.exit(1)


def cited(results):
    return [place(e.get("at")) for v in results.values() for e in v.get("evidence") or []]


def unlinked(index, results):
    """Routes, screens and rule-bearing functions that no verdict cites and that name no document ID."""
    code = code_trace.Code(index)
    used = cited(results)
    out = []
    for f in code.files:
        if f["test"]:
            continue
        smallest = lambda line: min((s for s in f["symbols"] if s["from"] <= line <= s["end"]), key=lambda s: s["end"] - s["from"], default=None)
        reached = lambda a, b: any(p == f["path"] and a <= n <= b for p, n in used) or any(a <= x["line"] <= b for x in f["ids"])
        listed = []          # symbol ranges already listed
        for r in f["routes"]:
            s = smallest(r["line"])
            span = (s["from"], s["end"]) if s else (r["line"], r["line"])
            if not reached(*span):
                out.append({"kind": "route", "what": f"{r['method']} {r['path']}", "at": f"{f['path']}:{r['line']}"}); listed.append(span)
        for u in f["ui"]:
            s = smallest(u["line"])
            if not reached(*((s["from"], s["end"]) if s else (u["line"], u["line"]))):
                out.append({"kind": "UI text", "what": u["text"], "at": f"{f['path']}:{u['line']}"})
        for s in f["symbols"]:
            if s["kind"] != "function" or (s["from"], s["end"]) in listed or reached(s["from"], s["end"]):
                continue
            logic = any(s["from"] <= c["line"] <= s["end"] for c in f["comparisons"] + f["roles"])
            helper = re.search(r"(?i)(require|check|ensure|assert|has)_?(role|permission|authority)", s["name"])
            if logic and not helper:
                out.append({"kind": "function with a business rule", "what": s["name"], "at": f"{f['path']}:{s['line']}"})
    return out


def cmd_reverse(a):
    results = read(a.work, "code_results.json", {})
    if not results:
        sys.exit("the reverse pass comes after the verdicts: record them first")
    out = unlinked(need(a.work, "code_index.json", "code_index.py <code>"), results)
    write(a.work, "code_reverse.json", out)
    md = ["# Code without a counterpart in the document", "Extra behaviour, or a requirement the document lacks: the user decides."]
    md += [f"- {x['kind']}: {x['what']} ({x['at']})" for x in out] or ["- none"]
    (Path(a.work) / "code_reverse.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"{len(out)} item(s) without a counterpart -> {a.work}/code_reverse.md")
    print(f"READ {a.work}/code_reverse.md; one that does implement a rule belongs into that rule's evidence (record, then reverse again)")


def state_of(work, step):
    return (progress.load(Path(work) / "progress.json").get("steps") or {}).get(step) or {}


def skipped(work, step):
    v = state_of(work, step)
    return v.get("reason", "") if v.get("state") == "skipped" else ""


def evaluate(work):
    """(report body, errors)."""
    scope = need(work, "code_scope.json", "code_check.py scope")
    index, trace, results, reverse = read(work, "code_index.json"), read(work, "code_trace.json"), read(work, "code_results.json", {}), read(work, "code_reverse.json")
    errors, rules = [], scope["rules"]
    made = {"code-index": index, "code-trace": trace, "code-reverse": reverse}
    waiting = {"code-index": [f"{i} cites code" for i, v in results.items() if v.get("evidence")] + (["code_trace.json"] if trace else []),
               "code-trace": [f"{r['id']} (in scope: it needs a verdict, ❓ with a note at least)" for r in rules],
               "code-reverse": [f"{x['what']} (in code_reverse.json)" for x in reverse or []]}
    steps = []
    for step in STEPS:
        why = skipped(work, step)
        if why and waiting[step]:
            errors.append(f"the skip of step «{step}» is rejected, {len(waiting[step])} item(s) need it: " + "; ".join(waiting[step][:5]))
        elif why:
            steps.append(f"- {step}: SKIPPED ({why})")
        elif made[step] is None:
            errors.append(f"step «{step}» not run: run it, or record why not: progress.py step work/progress.json {step} skipped --reason \"…\"")
            steps.append(f"- {step}: NOT RUN")
        else:
            steps.append(f"- {step}: done")
    code = code_trace.Code(index) if index else None
    untested, rows = [], []
    for r in rules:
        rid, v = r["id"], results.get(r["id"])
        issues = ((trace or {}).get(rid) or {}).get("issues", [])
        if not v:
            errors.append(f"{rid}: no verdict")
            rows.append((r, "❓", {"note": "NO VERDICT"}, []))
            continue
        errors += check_row(rid, v, code) if code else []
        judged = v.get("items") or {}
        for i in issues:
            j = judged.get(i["id"]) or {}
            if j.get("verdict") not in ("real", "not-a-finding") or not str(j.get("reason", "")).strip():
                errors.append(f"{rid}: judge the difference {i['id']} ({i['what']}): items = real | not-a-finding, with a reason")
            elif j["verdict"] == "real" and sym(v) in ("✅", "➖"):
                errors.append(f"{rid}: {sym(v)} while the difference {i['id']} is judged real")
        tests = []
        if code and sym(v) == "✅":
            tests = code_trace.tests_for(r, code, cited({rid: v}))
            if not tests:
                untested.append(rid)
        rows.append((r, sym(v), v, tests))
    rows.sort(key=lambda x: (VALID.index(x[1]) if x[1] in VALID else 9, x[0]["id"]))
    cell = lambda s: squeeze(s).replace("|", "¦")
    count = {s: sum(x[1] == s for x in rows) for s in VALID}
    out = ["## Summary", f"- Rules in scope: {len(rules)} — " + ", ".join(f"{s} {n}" for s, n in count.items()),
           f"- Register: {scope['register']} reused; filters: {'; '.join(scope['filters']) or 'none'}",
           f"- Left out: {len(scope['excluded'])}" + ("" if not scope["excluded"] else " — " + "; ".join(f"{x['id']} ({x['why']})" for x in scope["excluded"])),
           f"- Without a test (testsiz): {', '.join(untested) or 'none'}",
           "- Static check only: nothing was run. Runtime behaviour, external services, database contents and deployment settings are not verified.",
           "- Document-mode steps (visual, self-rules, identity, internal): not applicable in code-conformance mode",
           *steps, "", "## Code conformance matrix", "| Rule | Result | file:line | Evidence / Where looked | Tests |", "|---|---|---|---|---|"]
    for r, s, v, tests in rows:
        places = ", ".join(e["at"] for e in v.get("evidence") or [])
        said = "; ".join(f"«{e['quote']}»" for e in v.get("evidence") or [])
        looked = ("searched: " + ", ".join(v["searched"])) if v.get("searched") else ""
        out.append(f"| {r['id']} | {s} | {cell(places) or '—'} | {cell(' '.join(x for x in (said, v.get('note', ''), looked) if x))} | "
                   + (cell(tests[0]) + (f" (+{len(tests) - 1})" if len(tests) > 1 else "") if tests else ("**untested**" if s == "✅" else "—")) + " |")
    out += ["", "## Code without a counterpart in the document", "Extra behaviour, or a requirement the document lacks: the user decides."]
    out += [f"- {x['kind']}: {x['what']} ({x['at']})" for x in reverse] if reverse else ["- none" if reverse is not None else "- not checked"]
    return "\n".join(out) + "\n", errors


def cmd_report(a):
    body, errors = evaluate(a.work)
    Path(a.out).write_text("# Code Conformance Report\n\n" + body + "\n" + "\n".join(cost.section(a.work)) + "\n", encoding="utf-8")
    print(f"report -> {a.out}; {len(errors)} open problem(s)" + (" (see verify)" if errors else ""))


def cmd_verify(a):
    body, errors = evaluate(a.work)
    text = Path(a.report).read_text(encoding="utf-8")
    missing = [l for l in body.splitlines() if l.strip() and l not in text.splitlines()]
    if missing:
        errors.append(f"the report is missing or has stale lines (run report again): {missing[0][:90]} (+{len(missing) - 1})")
    if errors:
        print("VERIFICATION FAILED — not finished:\n  " + "\n  ".join(errors)); sys.exit(1)
    progress.finish(a.work)
    print(f"VERIFICATION OK: {len(read(a.work, 'code_scope.json')['rules'])} rules, one row each")


def cmd_link(a):
    import code_link
    code_link.link(a.work, a.graph)


def main():
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)
    def add(name, f):
        p = sp.add_parser(name); p.add_argument("--work", default="work"); p.set_defaults(f=f); return p
    p = add("scope", cmd_scope); p.add_argument("--rules", required=True); p.add_argument("--report"); p.add_argument("--person"); p.add_argument("--only"); p.add_argument("--sections"); p.add_argument("--ids")
    add("trace", cmd_trace)
    add("record", cmd_record).add_argument("part")
    add("reverse", cmd_reverse)
    add("report", cmd_report).add_argument("-o", "--out", default="work/code_report.md")
    add("verify", cmd_verify).add_argument("report")
    add("link", cmd_link).add_argument("--graph", required=True)
    a = ap.parse_args(); a.f(a)


if __name__ == "__main__":
    import output
    output.run(main)
