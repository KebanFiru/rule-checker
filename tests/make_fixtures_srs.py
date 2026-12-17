#!/usr/bin/env python3
"""A SYNTHETIC specification pair sized like a reported real run (the real documents are not available): make_fixtures_srs.py OUTDIR
  target_srs_large.pdf  about 184 pages        ref_srs_large.pdf  681 numbered statements (521 rules, 160 facts)
  answers.json          rules, screen pages, planted defects
The candidate mix follows the reported counts (reverse 201, quality requirements 171, automation 71, groups 64, outcomes 60, terms 49,
multiplicity 34, values 29). HOW MANY of each a script can close is decided here, not measured on any real document: see SPLIT."""
import json, random, sys
from pathlib import Path
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, PageBreak, Image as RLImage

# (closable, open) per kind: fixed before the first measurement
SPLIT = {"reverse": (170, 31), "quality": (155, 16), "automation": (55, 16), "outcomes": (45, 15), "terms": (30, 19), "values": (8, 21),
         "multiplicity": (0, 34), "groups": (0, 64)}

AREAS = ("booking invoice catalogue enrolment payment report profile message archive audit schedule grade loan ticket contract room course "
         "exam fee refund quota waiver transcript advisor survey incident asset licence badge locker parking meal shuttle clinic").split()
KINDS = [("review", "days"), ("retention", "months"), ("limit", "items"), ("timeout", "minutes"), ("notice", "days"), ("attach", "MB"),
         ("confirm", "hours"), ("retry", "seconds"), ("reply", "days"), ("export", "months"), ("lock", "minutes"), ("grace", "days"),
         ("cache", "seconds"), ("history", "months"), ("queue", "items"), ("upload", "MB"), ("escalate", "hours"), ("remind", "days"),
         ("refresh", "seconds"), ("hold", "hours")]
SENTENCE = {k: f"The {{a}} {k} setting is {{v}} {u}." for k, u in KINDS}
GROUPS = ["All staff", "Every user", "All students", "Each member", "All applicants", "Every participant", "All employees", "Each author"]
WORDS = ("office record screen request period team list detail status change entry field note history page desk file form check date "
         "name number place line column").split()


def main():
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    fd = "/usr/share/fonts/truetype/dejavu/"
    pdfmetrics.registerFont(TTFont("DV", fd + "DejaVuSans.ttf")); pdfmetrics.registerFont(TTFont("DVB", fd + "DejaVuSans-Bold.ttf"))
    normal = ParagraphStyle("n", fontName="DV", fontSize=9, leading=12, spaceAfter=3)
    head = ParagraphStyle("h", fontName="DVB", fontSize=12, leading=15, spaceBefore=6, spaceAfter=5)
    images = sorted((Path(__file__).parent / "fixtures" / "coverage").glob("S-*.png"))
    rng = random.Random(11)
    prose = lambda n: " ".join(rng.choice(WORDS) for _ in range(n)).capitalize() + "."
    P = lambda t: Paragraph(t, normal)

    # ---- reference: 681 statements, 64 of them with group wording
    rules, n = {}, 0
    for a in AREAS:
        for kind, unit in KINDS:
            n += 1
            value = rng.randrange(3, 90)
            quote = SENTENCE[kind].format(a=a, v=value)
            fact = n > 521
            rules[f"{'F' if fact else 'R'}-{n:03d}"] = {"area": a, "kind": kind, "value": value, "unit": unit, "quote": quote, "verdict": "✅", "target": quote, "fact": fact}
    rules["F-681"] = {**rules["F-680"], "quote": "The office keeps one register of settings.", "target": "The office keeps one register of settings.", "kind": "register", "area": "office"}
    ids = list(rules)
    for k, rid in enumerate(ids[3:3 + SPLIT["groups"][1] * 8:8]):
        r = rules[rid]
        r["quote"] = f"{GROUPS[k % len(GROUPS)]} of the {r['area']} office confirm the {r['kind']} setting of {r['value']} {r['unit']}."
        r["target"] = r["quote"]
    for rid in ids[11:500:61]:
        rules[rid]["verdict"] = "❌"; rules[rid]["target"] = rules[rid]["quote"].replace(f" {rules[rid]['value']} ", f" {rules[rid]['value'] + 7} ")
    terms = [f"{a}{b}Z" for a in "BCDFG" for b in "HJKLMNPRTV"][:SPLIT["terms"][0] + SPLIT["terms"][1]]
    ref = []
    pages = [ids[i:i + 12] for i in range(0, len(ids), 12)]
    for page, share in enumerate(pages):
        flow = [Paragraph(f"{41 + page}. Policy of the {AREAS[page % 34]} office", head), P(prose(40))] + [P(rules[r]["quote"]) for r in share]
        if page == 0:
            flow += [P(f"The record kind {t[0]} {t[1]} Zone is abbreviated as ({t}).") for t in terms[:SPLIT["terms"][0]]]
        ref.append(flow + [P(prose(50))])

    # ---- target: the candidate material
    planted = {"reverse": [], "quality": [], "values": [], "terms": [], "multiplicity": [], "automation": [], "outcomes": []}
    items = []          # lists of paragraphs that stay together

    def add(kind, *texts, defect=None):
        items.append([*texts])
        if defect:
            planted[kind].append(defect)

    closable, open_ = SPLIT["reverse"]
    for i in range(closable):
        add("reverse", f"The {AREAS[i % 34]} {KINDS[i % 20][0]} handling number {i + 1} is as defined in Section {41 + i % len(pages)} of the policy.")
    for i in range(open_ - 6):
        add("reverse", f"The {AREAS[i % 34]} handling variant {i + 1} follows the usual practice according to the university regulation.")
    for i in range(6):
        t = f"The {AREAS[i]} surcharge is applied as required by Section {901 + i} of the policy."
        add("reverse", t, defect=f"Section {901 + i}")
    closable, open_ = SPLIT["quality"]
    for i in range(closable):
        add("quality", f"QR-P.{i + 1} The {AREAS[i % 34]} search response time is at most {rules[ids[i % 30 * 20]]['value']} days under normal load, measured by test.")
    for i in range(open_ // 2):
        add("quality", f"QR-S.{i + 1} The {AREAS[i]} service shall be secure and reliable.", defect=f"QR-S.{i + 1} ")
        add("quality", f"QR-U.{i + 1} The {AREAS[i]} page response time is short under load.", defect=f"QR-U.{i + 1} ")
    closable, open_ = SPLIT["automation"]
    for i in range(closable // 2):
        add("automation", f"FR-{i + 1} The system shall automatically sort the {AREAS[i % 34]} list number {i + 1}.")
        add("automation", f"QR-A.{i + 1} The automatic sorting of FR-{i + 1} reaches an accuracy of 95 percent, measured by test.")
    add("automation", "QR-A.99 The recommendation list has a stated error rate of 5 percent, measured by test.")
    for i in range(open_):
        t = f"FR-{500 + i} The system shall automatically classify the {AREAS[i]} entries of kind {i + 1}."
        add("automation", t, defect=f"FR-{500 + i} ")
    closable, open_ = SPLIT["outcomes"]
    for i in range(closable // 3):
        add("outcomes", f"UC-{i + 1} Handle the {AREAS[i]} request", f"1. The clerk submits the {AREAS[i]} form.",
            f"2. The system saves the {AREAS[i]} record number {i + 1}.", f"3. The system sends the {AREAS[i]} notice number {i + 1}.",
            f"4. The system updates the {AREAS[i]} list number {i + 1}.")
    for i in range(open_):
        add("outcomes", f"A confirmation of the {AREAS[i]} outcome {i + 1} is also sent to the office.", defect=f"outcome {i + 1} is also")
    for i, t in enumerate(terms):
        add("terms", f"The {AREAS[i % 34]} screen shows the {t} column.", defect=None if i < SPLIT["terms"][0] else t)
    planted["terms"] = terms[SPLIT["terms"][0]:]
    for i in range(SPLIT["multiplicity"][1]):
        add("multiplicity", f"A {AREAS[i]} entry {i + 1} has exactly one owner in the data model.", defect=f"entry {i + 1} has exactly one")
    closable, open_ = SPLIT["values"]
    for i in range(closable):
        add("values", f"We assume the {AREAS[i]} mirror delay is {1000 + i} seconds because the vendor states it.")
    for i in range(open_):
        add("values", f"The {AREAS[i]} mirror is rebuilt after {2000 + i} seconds.", defect=f"{2000 + i} seconds")

    rng.shuffle(items)
    body = [r for r in ids if rules[r]["target"]]
    screen_pages = set(range(7, 184, 11))          # 17 screen pages
    text_pages = [p for p in range(184) if p not in screen_pages]
    target, screens = [], []
    for page in range(184):
        if page in screen_pages:
            name = f"S-{len(screens) + 1}"
            screens.append({"id": name, "page": page + 1})
            target.append([Paragraph(f"Screen {name}", head), P(f"The screen {name} shows the current state of the work."),
                           RLImage(str(images[(len(screens) - 1) % len(images)]), width=9 * cm, height=5 * cm)])
            continue
        k = text_pages.index(page)
        flow = [Paragraph(f"1.{k + 1} Behaviour of the {AREAS[k % 34]} office", head), P(prose(60))]
        flow += [P(rules[r]["target"]) for r in body[k * len(body) // len(text_pages):(k + 1) * len(body) // len(text_pages)]]
        for group in items[k * len(items) // len(text_pages):(k + 1) * len(items) // len(text_pages)]:
            flow += [P(t) for t in group]
        target.append(flow + [P(prose(50))])

    def footer(c, d):
        c.setFont("DV", 7); c.drawString(9 * cm, 1 * cm, f"Page {d.page}")

    def build(path, pages_):
        flow = []
        for i, page in enumerate(pages_):
            flow += page + ([PageBreak()] if i < len(pages_) - 1 else [])
        SimpleDocTemplate(str(path), pagesize=A4, invariant=1, topMargin=1.5 * cm, bottomMargin=1.6 * cm).build(flow, onFirstPage=footer, onLaterPages=footer)

    build(out / "ref_srs_large.pdf", ref)
    build(out / "target_srs_large.pdf", target)
    (out / "answers.json").write_text(json.dumps({"_note": "SYNTHETIC", "split": SPLIT, "rules": rules, "screens": screens, "planted": planted},
                                                 ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"synthetic: {len(rules)} statements, {len(pages)} reference pages, 184 target pages, {len(screens)} screens")


if __name__ == "__main__":
    main()
