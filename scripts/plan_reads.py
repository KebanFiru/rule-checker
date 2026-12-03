#!/usr/bin/env python3
"""Reading plan: which place of the target each rule looks at, so a place is read once and all its rules are judged from it.

  plan_reads.py plan work/ex/target.txt [...] --rules work/rules.json [-o work/read_plan.json]
        a region is an ID block (use case, requirement, clause) or else a section. Writes read_plan.json and read_plan.md: regions with
        their pages, rules and the matching lines ±2; rules without a candidate are listed (search the whole text for them).
  plan_reads.py full-page work/ex/target.txt --page 3 --rule R-007 --reason "why the snippet is not enough"
        writes the whole page to work/full_page_<doc>_p3.txt and records the read in work/reads.json (counted in the cost summary)
"""
import argparse, json, re, sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import id_index, section_inventory, scanners, param_check, profiles
from id_index import parse_lines, doc_stem
from matrix import keywords, load_rules
from search import window, merged, fold

AROUND, PER_RULE = 2, 2          # lines around a hit; regions per rule
WIDE_TYPES = ("prohibition", "format", "terminology", "template section")


def wide(rule, quantifiers):
    """A rule about the whole document (every …, a prohibition, a format, a term, an absence) has no region: it needs the whole text."""
    quote = fold(str((rule.get("source") or {}).get("quote") or rule.get("quote") or ""))
    return (str(rule.get("type", "")).lower() in WIDE_TYPES          # not "scope": registers write "whole document" by habit
            or bool(re.search(r"(?<!\w)(" + "|".join(quantifiers) + r"|not|never)(?!\w)", quote)))


def regions_of(path, patterns):
    """[name of the region of every line]: the ID block the line stands in, else its section."""
    rows = list(parse_lines(path))
    at = {loc: i for i, (loc, _) in enumerate(rows)}
    out = [""] * len(rows)
    for s in section_inventory.scan_doc(path):
        start = at.get(s["start"], 0)
        out[start:] = [s["id"].split("#", 1)[1]] * (len(rows) - start)
    for b in id_index.blocks_by_id(rows, patterns):
        if not b["key"].startswith(("H:", "(")):
            i = at[b["loc"]]
            out[i:i + b["nlines"]] = [b["key"]] * len(out[i:i + b["nlines"]])
    return rows, out


def same_parameter(rule, docs, concepts):
    """(doc, line number) of the target lines giving a value of a parameter the rule gives a value of."""
    quote = str((rule.get("source") or {}).get("quote") or rule.get("quote") or "")
    want = {param_check.bind(quote, v[0], v[1], concepts) for v in param_check.find_values(quote)} - {None}
    return [(doc, i) for doc, (rows, _) in docs.items() for i, (_, text) in enumerate(rows)
            if want & {param_check.bind(text, v[0], v[1], concepts) for v in param_check.find_values(text)}] if want else []


def plan(targets, rules, patterns, concepts=None):
    concepts = param_check.load_concepts(None, profiles.active(None))[0] if concepts is None else concepts
    docs = {doc_stem(f): regions_of(f, patterns) for f in targets}
    groups, nothing, whole = {}, [], []
    quantifiers = scanners.lexicon()["quantifiers"]
    for r in rules:
        if wide(r, quantifiers):
            whole.append(r["id"]); continue
        words = [fold(k) for k in keywords(r)]
        scored = []
        found = [(doc, i, region[i], [k for k in words if k in fold(text)]) for doc, (rows, region) in docs.items() for i, (_, text) in enumerate(rows)]
        count = Counter(k for *_, got in found for k in got)          # a rare keyword says more about the place than a frequent one
        scored = [(-sum(1 / count[k] for k in got), doc, i, name) for doc, i, name, got in found if got]
        scored.sort()
        mine = []
        for _, doc, i, name in scored:
            if (doc, name) not in mine and len(mine) < PER_RULE:
                mine.append((doc, name))
        # a rule with a value: EVERY place that gives a value of the same parameter, wherever it is (that is where it gets contradicted)
        same = [(0, doc, i, docs[doc][1][i]) for doc, i in same_parameter(r, docs, concepts)]
        mine += [x for x in dict.fromkeys((doc, name) for _, doc, _, name in same) if x not in mine]
        scored += same
        if not scored:
            nothing.append(r["id"]); continue
        for doc, name in mine:
            g = groups.setdefault((doc, name), {"rules": [], "hits": set()})
            g["rules"].append(r["id"])
            g["hits"] |= {i for _, d, i, n in scored if (d, n) == (doc, name)}
    out = []
    for (doc, name), g in sorted(groups.items(), key=lambda kv: (kv[0][0], min(kv[1]["hits"]))):
        rows, region = docs[doc]
        inside = [i for i, n in enumerate(region) if n == name]
        read = sorted({j for i in g["hits"] for j in window(len(rows), i, AROUND) if region[j] == name})
        locs = [rows[i][0] for i in inside]
        out.append({"doc": doc, "region": name, "from": locs[0], "to": locs[-1],
                    "pages": sorted({int(m.group(1)) for l in locs if (m := re.match(r"p(\d+):", l))}), "rules": g["rules"],
                    "region_chars": sum(len(rows[i][0]) + len(rows[i][1]) + 2 for i in inside),
                    "snippet_chars": sum(len(rows[i][0]) + len(rows[i][1]) + 2 for i in read),
                    "snippets": [[f"{rows[i][0]}\t{rows[i][1]}" for i in range(a, b + 1)] for a, b in merged(read)]})
    return {"regions": out, "no_candidate": nothing, "whole_text": whole, "full_text_chars": sum(len(l) + len(t) + 2 for rows, _ in docs.values() for l, t in rows)}


def cmd_plan(a):
    patterns, _ = id_index.load_patterns(None, Path(a.out).parent, None)
    data = plan(a.targets, load_rules(a.rules), patterns, param_check.load_concepts(None, profiles.active(Path(a.out).parent))[0])
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    md = ["# Reading plan: read a region once, judge its rules one by one (each with its own evidence)"]
    for g in data["regions"]:
        md += ["", f"## {g['doc']} {g['region']}  ({g['from']}..{g['to']})  rules: {', '.join(g['rules'])}"]
        for block in g["snippets"]:
            md += block + ["…"]
    md += ["", "## Document-wide rules: read the whole target once, then judge each of these", ", ".join(data["whole_text"]) or "none"]
    md += ["", "## No candidate (search the whole text before judging)", ", ".join(data["no_candidate"]) or "none"]
    out.with_suffix(".md").write_text("\n".join(md) + "\n", encoding="utf-8")
    total = sum(g["snippet_chars"] for g in data["regions"])
    print(f"{len(data['regions'])} region(s), {len(data['whole_text'])} document-wide rule(s) (they need the whole text once), "
          f"{len(data['no_candidate'])} rule(s) without a candidate; snippets {total} characters, full text {data['full_text_chars']} -> {out.with_suffix('.md')}")


def cmd_full_page(a):
    work = Path(a.work)
    if not a.reason.strip():
        sys.exit("a full-page read needs --reason")
    rows = [(l, t) for l, t in parse_lines(a.target) if l.startswith(f"p{a.page}:")]
    if not rows:
        sys.exit(f"page {a.page} has no text in {a.target}")
    text = "".join(f"{l}\t{t}\n" for l, t in rows)
    out = work / f"full_page_{doc_stem(a.target)}_p{a.page}.txt"
    out.write_text(text, encoding="utf-8")
    log = work / "reads.json"
    data = json.loads(log.read_text(encoding="utf-8")) if log.exists() else []
    data.append({"doc": doc_stem(a.target), "page": a.page, "rule": a.rule, "reason": a.reason.strip(), "chars": len(text)})
    log.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"page {a.page}: {len(text)} characters -> {out} (recorded)")


def main():
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("plan"); p.add_argument("targets", nargs="+"); p.add_argument("--rules", required=True); p.add_argument("-o", "--out", default="work/read_plan.json"); p.set_defaults(f=cmd_plan)
    p = sp.add_parser("full-page"); p.add_argument("target"); p.add_argument("--page", type=int, required=True); p.add_argument("--rule", required=True)
    p.add_argument("--reason", required=True); p.add_argument("--work", default="work"); p.set_defaults(f=cmd_full_page)
    a = ap.parse_args(); a.f(a)


if __name__ == "__main__":
    import output
    output.run(main)
