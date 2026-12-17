#!/usr/bin/env python3
"""A document laid out like a real specification, for the compact view (committed: fixtures/compact/manual.pdf):
  make_fixtures_compact.py OUTDIR      (test image: ReportLab)
Running header on every page (one page carries another version: it must stay visible), footer `Page N of M` from page 2 on
(the cover has none), a table of contents with dot leaders, wrapped justified paragraphs, a numbered list, and a table whose
header row repeats on every page it spans."""
import sys
from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, PageBreak, Table, TableStyle

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
FD = "/usr/share/fonts/truetype/dejavu/"
pdfmetrics.registerFont(TTFont("DV", FD + "DejaVuSans.ttf")); pdfmetrics.registerFont(TTFont("DVB", FD + "DejaVuSans-Bold.ttf"))
N = ParagraphStyle("n", fontName="DV", fontSize=10, leading=13, spaceAfter=6, alignment=TA_JUSTIFY)
H = ParagraphStyle("h", fontName="DVB", fontSize=13, leading=16, spaceBefore=8, spaceAfter=6)
T = ParagraphStyle("t", fontName="DV", fontSize=10, leading=14)
PAGES = 7
ODD = 6          # the page whose header names an older version
SECTIONS = ["Introduction", "Scope", "Definitions", "Payment flow", "Refunds", "Security", "Reporting", "Operations", "Appendix"]

SUBJECTS = ["card payment", "bank transfer", "refund request", "customer account", "provider call", "audit record", "daily report",
            "operator alert", "currency rate", "fraud check", "settlement file", "service log"]
VERBS = ["is recorded with the amount, the currency and the time of the request", "is checked against the limits of the customer contract",
         "is repeated when the external provider does not answer within the agreed time", "is shown to the operator on duty together with its state",
         "is kept for audit purposes and removed after the retention period has passed", "is signed before it leaves the service"]


def text(seed, n):
    """n sentences that differ from section to section (real documents rarely repeat whole paragraphs)."""
    return " ".join(f"Each {SUBJECTS[(seed * 5 + k) % len(SUBJECTS)]} of the {SECTIONS[seed - 1].lower()} part "
                    f"{VERBS[(seed + k * 7) % len(VERBS)]}." for k in range(n))


def page(canvas, doc):
    canvas.saveState(); canvas.setFont("DV", 8)
    n = canvas.getPageNumber()
    canvas.drawString(2 * cm, A4[1] - 1.2 * cm, f"ACME Ltd. - Payment Service Specification v{'2.0' if n == ODD else '2.1'} - Confidential")
    if n > 1:
        canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"Page {n - 1} of {PAGES - 1}")
    canvas.restoreState()


story = [Paragraph("Payment Service Specification", H), Paragraph("Version 2.1, approved by the architecture board.", N), PageBreak(),
         Paragraph("Contents", H)]
story += [Paragraph(f"{i}. {s} {'.' * (70 - len(s))} {i + 1}", T) for i, s in enumerate(SECTIONS, 1)]
story.append(PageBreak())
for i, s in enumerate(SECTIONS, 1):
    story.append(Paragraph(f"{i}. {s}", H))
    story += [Paragraph(text(i, 8), N), Paragraph(text(i % len(SECTIONS) + 1, 5), N)]
    if s == "Payment flow":
        story += [Paragraph(f"{k}. The service {v}.", T) for k, v in enumerate(
            ["checks the customer number", "reserves the amount", "sends the request to the provider", "records the answer"], 1)]
        rows = [["ID", "Requirement", "Priority", "Owner"]] + [
            [f"PAY-{k:02d}", f"Record step {k} with its time stamp.", "high" if k % 3 else "low", "Payments team"]
            for k in range(1, 61)]
        tb = Table(rows, colWidths=[2 * cm, 9.5 * cm, 2 * cm, 3 * cm], repeatRows=1)
        tb.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "DV", 8), ("GRID", (0, 0), (-1, -1), 0.3, colors.grey)]))
        story.append(tb)
doc = SimpleDocTemplate(str(OUT / "manual.pdf"), pagesize=A4, topMargin=2 * cm, bottomMargin=2 * cm, leftMargin=2 * cm, rightMargin=2 * cm,
                        title="Payment Service Specification", author="rule-check tests", creator="rule-check tests")
doc.build(story, onFirstPage=page, onLaterPages=page)
print(OUT / "manual.pdf")
