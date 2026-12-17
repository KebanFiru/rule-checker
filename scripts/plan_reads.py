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
import compact, id_index, section_inventory, scanners, param_check, profiles
from id_index import parse_lines, doc_stem
from matrix import keywords, load_rules
from search import window, merged, fold

AROUND, PER_RULE, WIDE_HITS = 2, 2, 12          # lines around a hit; regions per rule; hit lines shown for a document-wide rule
COPIES = 3          # lines that restate a rule's sentence, always shown
PER_REGION, SAME_ALL = 3, 8          # best lines of a rule in one region; up to so many same-parameter lines are all shown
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


def near_copies(rule, docs):
    """(doc, line number) of the lines that repeat most words of the rule's own sentence: where it is restated, rightly or wrongly.
    The register keywords may be labels the target never uses, so this does not depend on them."""
    words = {fold(k) for k in keywords({"quote": quote(rule)})}
    if len(words) < 3:
        return []
    scored = sorted((-len(got), doc, i) for doc, (rows, _) in docs.items() for i, (_, text) in enumerate(rows)
                    if len(got := [w for w in words if w in fold(text)]) >= max(3, 0.6 * len(words)))
    return [(doc, i) for _, doc, i in scored[:COPIES]]


def plan(targets, rules, patterns, concepts=None, around=AROUND):
    concepts = param_check.load_concepts(None, profiles.active(None))[0] if concepts is None else concepts
    docs = {doc_stem(f): regions_of(f, patterns) for f in targets}
    groups, nothing, whole, absent = {}, [], [], []
    quantifiers = scanners.lexicon()["quantifiers"]
    for r in rules:
        words = [fold(k) for k in keywords(r)]
        # words the rule quotes («"can" or "may"») are what a prohibition or a term rule is about
        words += [fold(x) for x in re.findall(r'["“«]([^"”»]{2,40})["”»]', str((r.get("source") or {}).get("quote") or "")) if fold(x) not in words]
        scored = []
        found = [(doc, i, region[i], [k for k in words if k in fold(text)]) for doc, (rows, region) in docs.items() for i, (_, text) in enumerate(rows)]
        count = Counter(k for *_, got in found for k in got)          # a rare keyword says more about the place than a frequent one
        scored = [(-sum(1 / count[k] for k in got), doc, i, name) for doc, i, name, got in found if got]
        if not scored:          # its terms are nowhere (that may BE the finding): find the place through the other words of the quote
            quote = str((r.get("source") or {}).get("quote") or r.get("quote") or "")
            words = [fold(k) for k in keywords({"quote": quote})]
            found = [(doc, i, region[i], [k for k in words if k in fold(text)]) for doc, (rows, region) in docs.items() for i, (_, text) in enumerate(rows)]
            count = Counter(k for *_, got in found for k in got)
            scored = [(-sum(1 / count[k] for k in got), doc, i, name) for doc, i, name, got in found if got]
            if scored:
                absent.append(r["id"])
        scored.sort()
        if wide(r, quantifiers) and scored:          # no region: the hits of its terms over the WHOLE text, ±2 lines each
            hit = {doc: [i for _, d, i, _ in scored if d == doc] for doc in docs}
            shown, left = {}, WIDE_HITS
            for _, doc, i, _ in scored:
                if left:
                    shown.setdefault(doc, set()).update(window(len(docs[doc][0]), i, around)); left -= 1
            blocks = [[f"{docs[d][0][i][0]}\t{docs[d][0][i][1]}" for i in range(a, b + 1)] for d, want in sorted(shown.items()) for a, b in merged(want)]
            whole.append({"rule": r["id"], "terms": words, "hit_lines": sum(map(len, hit.values())), "not_shown": max(0, len(scored) - WIDE_HITS),
                          "snippet_chars": sum(len(l) + 1 for b in blocks for l in b), "snippets": blocks})
            continue
        mine = []
        for _, doc, i, name in scored:
            if (doc, name) not in mine and len(mine) < PER_RULE:
                mine.append((doc, name))
        # a rule with a value: EVERY place that gives a value of the same parameter, wherever it is (that is where it gets contradicted)
        found_same = same_parameter(r, docs, concepts)
        if len(found_same) > SAME_ALL:          # a common unit in a long document: keep the lines that also use a word of the rule
            near = [(doc, i) for doc, i in found_same if any(k in fold(t) for k in words for t in (docs[doc][0][i][1], docs[doc][0][max(0, i - 1)][1]))]
            found_same = sorted(near, key=lambda x: -sum(k in fold(docs[x[0]][0][x[1]][1]) for k in words))[:SAME_ALL]
        found_same = list(dict.fromkeys(found_same + near_copies(r, docs)))
        same = [(0, doc, i, docs[doc][1][i]) for doc, i in found_same]
        mine += [x for x in dict.fromkeys((doc, name) for _, doc, _, name in same) if x not in mine]
        scored += same
        if not scored:
            nothing.append(r["id"]); continue
        for doc, name in mine:
            g = groups.setdefault((doc, name), {"rules": [], "hits": set()})
            g["rules"].append(r["id"])
            g["hits"] |= set([i for _, d, i, n in scored if (d, n) == (doc, name)][:PER_REGION])          # scored is best first
            g["hits"] |= {i for _, d, i, n in same if (d, n) == (doc, name)}          # a same-parameter line is never cut
    out = []
    for (doc, name), g in sorted(groups.items(), key=lambda kv: (kv[0][0], min(kv[1]["hits"]))):
        rows, region = docs[doc]
        inside = [i for i, n in enumerate(region) if n == name]
        read = sorted({j for i in g["hits"] for j in window(len(rows), i, around) if region[j] == name})
        locs = [rows[i][0] for i in inside]
        out.append({"doc": doc, "region": name, "from": locs[0], "to": locs[-1],
                    "pages": sorted({int(m.group(1)) for l in locs if (m := re.match(r"p(\d+):", l))}), "rules": g["rules"],
                    "region_chars": sum(len(rows[i][0]) + len(rows[i][1]) + 2 for i in inside),
                    "snippet_chars": sum(len(rows[i][0]) + len(rows[i][1]) + 2 for i in read),
                    "snippets": [[f"{rows[i][0]}\t{rows[i][1]}" for i in range(a, b + 1)] for a, b in merged(read)]})
    read = {line for g in out + whole for b in g["snippets"] for line in b}          # a line is read once, however many rules look at it
    return {"regions": out, "no_candidate": nothing, "document_wide": whole, "terms_absent": absent, "read_chars": sum(len(l) + 1 for l in read), "full_text_chars": sum(len(l) + len(t) + 2 for rows, _ in docs.values() for l, t in rows)}


def quote(rule):
    return str((rule.get("source") or {}).get("quote") or rule.get("quote") or "")


def id_runs(ids):
    """["R-001", "R-002", "R-003", "R-007"] -> "R-001–R-003, R-007" (consecutive numbers of one prefix, in the given order)."""
    out = []
    for i in ids:
        m = re.match(r"(.*?)(\d+)$", i)
        last = out[-1] if out else None
        if m and last and last[0] == m.group(1) and int(m.group(2)) == last[3] + 1 and len(m.group(2)) == len(last[2]):
            last[1], last[3] = i, int(m.group(2))
        else:
            out.append([m.group(1) if m else None, i, m.group(2) if m else "", int(m.group(2)) if m else -9, i])
    return ", ".join(x[4] if x[4] == x[1] else f"{x[4]}–{x[1]}" for x in out)


def compact_lines(blocks, seen, page):
    """Snippet blocks as `L<n>| text`, a `== p<page>` line when the page changes; lines in `seen` are not printed again.
    Returns (lines, page)."""
    out = []
    for block in blocks:
        new = [l for l in block if l not in seen]
        seen.update(new)
        for l in new:
            loc, text = l.split("\t", 1)
            m = re.match(r"p(\d+):(.+)$", loc)
            if m and m.group(1) != page:
                page = m.group(1); out.append(f"== p{page}")
            out.append(f"{m.group(2) if m else loc}| {compact.shrink(text)}")
        if new:
            out.append("…")
    return out, page


def render_compact(data):
    """The plan as rc.py shows it: every line once, `L<n>| text` under `== <doc>` / `== p<page>`, rule IDs as runs, empty parts left out."""
    md = ["Reading plan: read a region once, judge its rules one by one, each with its own evidence. Cite lines as p<page>:L<n>."]
    seen, doc, page = set(), None, None
    for g in data["regions"]:
        if g["doc"] != doc:
            doc, page = g["doc"], None; md.append(f"=== {doc}")
        same_page = re.match(r"(p\d+):(L\d+)$", g["from"]) and g["from"].split(":")[0] == g["to"].split(":")[0]
        span = "" if g["region"] == g["from"].split(":")[0] and same_page else f" ({g['from']}..{g['to'].split(':')[1] if same_page else g['to']})"
        md.append(f"## {g['region']}{span} rules: {id_runs(g['rules'])}")
        if re.fullmatch(r"p\d+", g["region"]):          # the heading names the page already
            page = g["region"][1:]
        lines, page = compact_lines(g["snippets"], seen, page)
        md += lines
    if data["document_wide"]:
        md += ["## Document-wide rules: judged from a search of the whole text (lines printed above are not repeated)"]
        for w in data["document_wide"]:
            at = [l.split("\t")[0] for b in w["snippets"] for l in b if any(k in fold(l) for k in w["terms"])]
            md.append(f"### {w['rule']} searched: {', '.join(w['terms'])} ({w['hit_lines']} line(s)"
                      + (f", {w['not_shown']} not shown: run search.py with these terms" if w["not_shown"] else "") + f") at: {', '.join(at)}")
            lines, page = compact_lines(w["snippets"], seen, None)
            md += lines
    if data["terms_absent"]:
        md.append("Terms found nowhere (placed through the quote's other words: check for an ABSENCE, search other wordings): " + id_runs(data["terms_absent"]))
    if data["no_candidate"]:
        md.append("No hit (add terms and search; an absence is recorded as «searched: terms, no hit»): " + id_runs(data["no_candidate"]))
    return "\n".join(md) + "\n"


def render(data):
    """The plan as text: every line once, however many rules look at it."""
    md = ["# Reading plan: read a region once, judge its rules one by one (each with its own evidence)"]
    seen = set()

    def fresh(blocks):          # every line is printed once; a block already printed is not repeated
        out = []
        for block in blocks:
            new = [l for l in block if l not in seen]
            seen.update(new)
            if new:
                out += new + ["…"]
        return out

    for g in data["regions"]:
        md += ["", f"## {g['doc']} {g['region']}  ({g['from']}..{g['to']})  rules: {', '.join(g['rules'])}"] + fresh(g["snippets"])
    md += ["", "## Document-wide rules: judged from a search of the whole text, not from one region", "Lines already printed above are not repeated; each rule names where its terms stand."]
    for w in data["document_wide"]:
        at = [l.split("\t")[0] for b in w["snippets"] for l in b if any(k in fold(l) for k in w["terms"])]
        md += ["", f"### {w['rule']}  searched: {', '.join(w['terms'])}  ({w['hit_lines']} line(s)"
               + (f", {w['not_shown']} not shown: run search.py with these terms" if w["not_shown"] else "") + f")  at: {', '.join(at)}"] + fresh(w["snippets"])
    md += ["", "## Terms found nowhere (placed through the quote's other words: check for an ABSENCE, and search other wordings)", ", ".join(data["terms_absent"]) or "none"]
    md += ["", "## No hit (add terms and search; an absence is recorded as «searched: terms, no hit»)", ", ".join(data["no_candidate"]) or "none"]
    return "\n".join(md) + "\n"


def cmd_plan(a):
    patterns, _ = id_index.load_patterns(None, Path(a.out).parent, None)
    data = plan(a.targets, load_rules(a.rules), patterns, param_check.load_concepts(None, profiles.active(Path(a.out).parent))[0])
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    out.with_suffix(".md").write_text(render(data), encoding="utf-8")
    total = data["read_chars"]
    print(f"{len(data['regions'])} region(s), {len(data['document_wide'])} document-wide rule(s) searched over the whole text, "
          f"{len(data['terms_absent'])} with terms found nowhere, {len(data['no_candidate'])} without a candidate; snippets {total} characters, full text {data['full_text_chars']} -> {out.with_suffix('.md')}")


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
