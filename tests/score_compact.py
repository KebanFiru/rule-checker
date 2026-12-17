#!/usr/bin/env python3
"""The compact view (scripts/compact.py): fewer characters, nothing lost, every citation still lands.   score_compact.py <outdir>
Exit 1 on a failed line."""
import re, subprocess, sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1]).resolve() / "compact"
sys.path.insert(0, str(REPO / "scripts"))
import compact, graph_store, rc
from id_index import parse_lines

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'✓' if ok else '✗'} {name}" + ("" if ok else f": {str(detail)[:300]}"))


def flat(s):
    return "".join(re.findall(r"\w+", s.lower()))


def lossless(rows, view):
    """What the model is shown holds every row: the rendered items (a pointer stands for the text it names) give the body rows in
    order; every header/footer template is named in full with its pages and matches each row it stands for."""
    items = view.items()
    by_loc = {it["loc"]: it["text"] for it in items}
    body = [l.split("| ", 1)[1] for l in compact.render(view) if not l.startswith("== p")]
    text = [by_loc[m.group(1)] if (m := re.fullmatch(r"\(= (\S+)\)", t)) else t for t in body]
    note = compact.furniture_note(view) or ""
    named = all(f"«{k}» on {compact.pages(ps)}" in note for k, ps in view.dropped(0, len(rows)).items())
    exact = all(re.fullmatch(re.escape(k).replace("\\#", r"\d+"), rows[i][1].strip()) for i, k in view.furniture.items())
    return len(body) == len(items) and named and exact and \
        flat(" ".join(text)) == flat(" ".join(t for i, (_, t) in enumerate(rows) if i not in view.furniture))


OUT.mkdir(parents=True, exist_ok=True)
ex = OUT / "ex"
pdfs = [REPO / "tests/fixtures/compact/manual.pdf", REPO / "tests/fixtures/coverage/target_ui.pdf", REPO / "tests/fixtures/target_srs.pdf"]
subprocess.run([sys.executable, str(REPO / "scripts/extract.py"), *map(str, pdfs), "-o", str(ex)], capture_output=True, check=True)

# ---------------------------------------------------------------- the laid-out manual
rows = list(parse_lines(ex / "manual.txt"))
view = compact.View(rows)
shown = "\n".join(compact.render(view))
check("nothing lost: rendered items (pointers expanded) + named header/footer give every extracted row",
      all(lossless(list(parse_lines(ex / f"{p.stem}.txt")), compact.View(list(parse_lines(ex / f"{p.stem}.txt")))) for p in pdfs))
check("running header and 'Page N of M' footer are not shown", "Page 3 of" not in shown and shown.count("v2.1 - Confidential") == 0, shown[:400])
check("a header that differs (v2.0 on one page) stays visible", shown.count("Specification v2.0") == 1)
note = compact.furniture_note(view) or ""
check("the header names each template in full with its pages", "«Page # of 6» on p2-7" in note and "v2.1 - Confidential» on p1-5, p7" in note, note)
check("dot leaders shrink, the page number stays", re.search(r"^L\d+\| 4\. Payment flow … 5$", shown, re.M), shown[:800])
check("wrapped lines become one item labelled with its line range", re.search(r"^L\d+-\d+\| Each ", shown, re.M))
check(f"no item joins more than {compact.JOIN} rows or crosses a page",
      all(it["last"] - it["first"] < compact.JOIN and compact.page_of(rows[it["first"]][0]) == compact.page_of(rows[it["last"]][0]) for it in view.items()))
check("table rows and numbered list items are never joined", all(" | " not in rows[i][1] for it in view.items() if it["last"] > it["first"]
                                                                  for i in range(it["first"], it["last"] + 1))
      and re.search(r"^L\d+\| 2\. The service reserves the amount\.$", shown, re.M))
before, after = compact.plain_size(rows), len(shown) + len(note) + 2
check(f"fewer characters than the plain line view the model was shown before: {before} -> {after} ({100 * (before - after) // before}% less)",
      after < before * 0.95)

# every quote of a joined item is found from the item's first line by the graph gate and the check sources
text = graph_store.Text([ex / "manual.txt"])
joined = [it for it in view.items() if it["last"] - it["first"] == compact.JOIN - 1]
ok = joined and all(text.has({"doc": "manual", **{k: v for k, v in graph_store.make_src("manual", it["loc"]).items() if k != "doc"},
                              "quote": " ".join(rows[it["last"]][1].split()[-4:])}) for it in joined)
check("graph gate: a quote from the last row of a joined item, cited at its first line (L9-14 -> L9), is accepted", ok)
src = __import__("checks").Sources(OUT, {"target": ["ex/manual.txt"]})
check("check sources accept the range label as location", src.has("target", rows[joined[0]["last"]][1], f"manual {joined[0]['loc']}"))

# ---------------------------------------------------------------- small cases
r = [(f"p{p}:L{l}", t) for p, ls in enumerate([
    ["Intro text that is long enough to be a wrapped line of a paragraph in the e-", "mail and the docu- wrapped again, long enough to be a full line of a docu-", "ment text ends here."],
    ["Short heading", "The email address is checked. This line is long enough to be wrapped too.", "continued here"]], 1) for l, t in enumerate(ls, 1)]
v = compact.View(r)
t = [it["text"] for it in v.items()]
check("a line-end hyphen is dropped only when the document spells the joined word", any("e-mail" not in x and "email and the docu-" in x and "a docu-ment text" in x for x in t), t)
check("a short line ends the item (heading)", "Short heading" in t, t)
r3 = [(f"p{p}:L{l}", t) for p in range(1, 6) for l, t in enumerate([f"Body text {'ABCDE'[p - 1]} that differs on every page and wraps onto the next", "the same tail on every page.", f"{p}"], 1)]
check("a lower-case paragraph tail repeated at the page bottom stays shown", "the same tail on every page." in "\n".join(compact.render(compact.View(r3))))
check("a bare page number is furniture", all(i in compact.furniture(r3) for i, (l, _) in enumerate(r3) if l.endswith("L3")))
docx = [("P1", "A paragraph."), ("P2", "Another paragraph."), ("T1R1", "a | b")]
check("DOCX paragraphs keep their own locations", [it["label"] for it in compact.View(docx).items()] == ["P1", "P2", "T1R1"])

ui = compact.View(list(parse_lines(ex / "target_ui.txt")))
whole, part = compact.render(ui), compact.render(ui, ui.items()[10]["first"])
first_loc = lambda lines: {l.split("| (= ")[1].rstrip(")") for l in lines if "| (= " in l}
check("a pointer names only text shown in the same output", first_loc(whole) and all(int(l.split(":")[0][1:]) >= compact.page_of(ui.rows[ui.items()[10]["first"]][0])
                                                                            for l in first_loc(part)), (first_loc(whole), first_loc(part)))
check("no pointers when dedupe is off (reference blocks)", not first_loc(compact.render(ui, dedupe=False)))
marks = {ui.items()[3]["first"]: "§ x#1", ui.items()[3]["first"] + 999: "§ outside"}
check("a section mark is printed once, a mark outside the rows is not", compact.render(ui, marks=marks).count("§ x#1") == 1
      and not any("outside" in l for l in compact.render(ui, marks=marks)))

# ---------------------------------------------------------------- rc.py blocks
blocks = rc.blocks_of("manual", ex / "manual.txt", "target", 1)
check("rc blocks cover every row once", blocks[0]["from"] == 0 and blocks[-1]["to"] == len(rows)
      and all(a["to"] == b["from"] for a, b in zip(blocks, blocks[1:])))
long_ex = OUT / "long"
subprocess.run([sys.executable, str(REPO / "scripts/extract.py"), str(REPO / "tests/fixtures/long/target_long.pdf"), "-o", str(long_ex)], capture_output=True, check=True)
lr = list(parse_lines(long_ex / "target_long.txt"))
lb = rc.blocks_of("target_long", long_ex / "target_long.txt", "target", 1)
sizes = []
for b in lb:
    o = rc.Out(); rc.show_block({"blocks": lb}, b, o); sizes.append(o.size)
check(f"long document: {len(lb)} blocks, each within the output budget", max(sizes) < rc.BUDGET and lb[-1]["to"] == len(lr), sizes)

# ---------------------------------------------------------------- rule blocks: the reading plan
import plan_reads
sys.path.insert(0, str(REPO / "tests"))
from rc_driver import plan_lines
check("rule IDs as runs", plan_reads.id_runs(["R-001", "R-002", "R-003", "R-007", "F-001", "F-002", "X"]) == "R-001–R-003, R-007, F-001–F-002, X",
      plan_reads.id_runs(["R-001", "R-002", "R-003", "R-007", "F-001", "F-002", "X"]))
rules = [{"id": f"R-{n:03d}", "source": {"quote": q}, "keywords": k} for n, (q, k) in enumerate([
    ("Every card payment is recorded with the amount.", ["card payment", "amount"]), ("Record step 12 with its time stamp.", ["step 12"]),
    ("The fraud check is signed.", ["fraud check"]), ("A zebra is never shown.", ["zebra"])], 1)]
data = plan_reads.plan([ex / "manual.txt"], rules, [], {})
full, short = plan_reads.render(data), plan_reads.render_compact(data)
want = [tuple(l.split("\t", 1)) for g in data["regions"] + data["document_wide"] for b in g["snippets"] for l in b]
got = plan_lines(short)
check("rule block: every evidence line once, with its full location and text", len(got) == len(set(got)) and
      {(l, compact.shrink(t)) for l, t in want} == set(got), (len(want), len(got)))
check("rule block: empty parts are left out, a rule whose terms are nowhere is named", "No hit" not in short and "Terms found nowhere" in short
      and short.rstrip().endswith("R-004"), short[-300:])
check(f"rule block: fewer characters than the plain plan ({len(full)} -> {len(short)}; long lines, so little to gain)", len(short) < len(full) * 0.98)

print(f"compact: {sum(results)}/{len(results)}")
sys.exit(0 if all(results) else 1)
