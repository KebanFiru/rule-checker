#!/usr/bin/env python3
"""A long document pair for the cost measurement (generated, not committed): make_fixtures_long.py OUTDIR
  target_long.pdf  150 pages: behaviour sections and 55 screen pages; planted: changed values, missing rules, one contradiction on a late page
  ref_long.pdf     120 pages: 150 numbered rules (one per area and kind) between pages of different but repetitive prose
  answers.json     rule id -> {quote, verdict, target text that decides it}; the screen pages (their images carry no planted defect)"""
import json, random, sys
from pathlib import Path
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, PageBreak, Image as RLImage

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
FD = "/usr/share/fonts/truetype/dejavu/"
pdfmetrics.registerFont(TTFont("DV", FD + "DejaVuSans.ttf")); pdfmetrics.registerFont(TTFont("DVB", FD + "DejaVuSans-Bold.ttf"))
N = ParagraphStyle("n", fontName="DV", fontSize=9, leading=12, spaceAfter=3)
H = ParagraphStyle("h", fontName="DVB", fontSize=12, leading=15, spaceBefore=6, spaceAfter=5)
PNG = sorted((Path(__file__).parent / "fixtures" / "coverage").glob("S-*.png"))
rng = random.Random(7)
AREAS = ["booking", "invoice", "catalogue", "enrolment", "payment", "report", "profile", "message", "archive", "audit",
         "schedule", "grade", "loan", "ticket", "contract"]
KINDS = [("review", "days", "The {a} review period is {v} days."), ("retention", "months", "The {a} record is kept for {v} months."),
         ("limit", "items", "A {a} list holds at most {v} items."), ("timeout", "minutes", "The {a} session ends after {v} minutes."),
         ("notice", "days", "The {a} notice is sent {v} days before the end date."), ("attach", "MB", "A {a} attachment is at most {v} MB."),
         ("confirm", "hours", "The {a} confirmation arrives within {v} hours."), ("retry", "seconds", "A failed {a} call is repeated after {v} seconds."),
         ("reply", "days", "A {a} question is answered within {v} days."), ("export", "months", "The {a} export covers {v} months.")]
WORDS = ("staff office record screen request value period team member list detail status change entry field note history page "
         "document system process owner step result form check date name number place report").split()


def prose(n):
    return " ".join(rng.choice(WORDS) for _ in range(n)).capitalize() + "."


rules, i = {}, 0
for a in AREAS:
    for kind, unit, sentence in KINDS:
        i += 1
        value = rng.randrange(3, 90)
        rules[f"R-{i:03d}"] = {"area": a, "kind": kind, "value": value, "unit": unit, "quote": sentence.format(a=a, v=value),
                               "verdict": "✅", "target": sentence.format(a=a, v=value)}
# planted defects: (rule, what the target says instead)
for rid in ("R-004", "R-027", "R-051", "R-078", "R-102", "R-131", "R-144", "R-149"):
    r = rules[rid]
    r["verdict"] = "❌"; r["target"] = r["quote"].replace(f" {r['value']} ", f" {r['value'] + 7} ")
for rid in ("R-033", "R-090", "R-148"):
    rules[rid]["verdict"] = "❌"; rules[rid]["target"] = ""          # missing from the target
conflict = rules["R-004"]          # also stated correctly on a late page: a contradiction inside the target


def footer(c, d):
    c.setFont("DV", 7); c.drawString(9 * cm, 1 * cm, f"Page {d.page}")


def build(path, pages):
    flow = []
    for n, page in enumerate(pages):
        flow += page + ([PageBreak()] if n < len(pages) - 1 else [])
    SimpleDocTemplate(str(path), pagesize=A4, invariant=1, topMargin=1.5 * cm, bottomMargin=1.6 * cm).build(flow, onFirstPage=footer, onLaterPages=footer)


# reference: 120 pages, rules spread over the first 100, then annex prose
ref, ids = [], list(rules)
for page in range(120):
    flow = [Paragraph(f"{page + 1}. {AREAS[page % len(AREAS)].title()} policy part {page + 1}", H), Paragraph(prose(70), N)]
    for rid in ids[page * 3 // 2:(page + 1) * 3 // 2] if page < 100 else []:
        flow.append(Paragraph(rules[rid]["quote"], N))
    flow += [Paragraph(prose(90), N), Paragraph(prose(90), N), Paragraph(prose(60), N)]
    ref.append(flow)
build(OUT / "ref_long.pdf", ref)

# target: 150 pages; every third page from page 10 on is a screen page until 55 screens exist
screens, body_ids = [], [r for r in ids if rules[r]["target"]]
screen_pages = [p for p in range(10, 150) if p % 5 in (0, 2)][:55]
text_pages = [p for p in range(150) if p not in screen_pages]
target = []
for page in range(150):
    flow = []
    if page in screen_pages:
        name = f"S-{len(screens) + 1}"
        screens.append({"id": name, "page": page + 1, "png": PNG[len(screens) % len(PNG)].name})
        flow = [Paragraph(f"Screen {name}", H), Paragraph(f"The screen {name} shows the current state of the work. {prose(40)}", N),
                RLImage(str(PNG[(len(screens) - 1) % len(PNG)]), width=9 * cm, height=5 * cm), Paragraph(prose(40), N)]
    else:
        k = text_pages.index(page)
        flow = [Paragraph(f"{k + 1}. Behaviour part {k + 1}", H), Paragraph(prose(80), N)]
        share = len(body_ids) / 90
        for rid in body_ids[int(k * share):int((k + 1) * share)] if k < 90 else []:
            flow.append(Paragraph(rules[rid]["target"], N))
        flow += [Paragraph(prose(90), N), Paragraph(prose(90), N)]
        if page == 141:
            flow.insert(2, Paragraph(conflict["quote"], N))          # late page: the right value, contradicting page ~3
    target.append(flow)
build(OUT / "target_long.pdf", target)
(OUT / "answers.json").write_text(json.dumps({"rules": rules, "screens": screens}, indent=1), encoding="utf-8")
print(f"ref_long.pdf 120 pages, {len(rules)} rules; target_long.pdf 150 pages, {len(screens)} screens")
