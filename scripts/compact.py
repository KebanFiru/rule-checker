#!/usr/bin/env python3
"""Compact view of extracted text: what the model reads, in fewer characters (standard library only).

The extracted file (<stem>.txt, one `p<page>:L<line>\t<text>` row per PDF line) stays the source of every location, quote check and
script. This module only changes how those rows are SHOWN; each shown item names the rows it came from, so a citation still lands
on real lines:
  furniture     running headers/footers (the same text in the first/last two lines of at least half the pages, the page number
                allowed to change) are not shown per page; the block header names each in full with the pages it stands on
  reflow        wrapped lines of one paragraph become one item labelled `L9-14` (at most JOIN rows, never across a page, a table row,
                a section start, a list/ID marker or a short line that ends a paragraph); `e-` + `mail` is joined without the hyphen
                only when the document spells the joined word elsewhere
  leaders       dot leaders and fill lines (`Intro ....... 3`, `______`) shrink to ` … ` / `___`
  duplicates    an item of at least DUP characters that repeats earlier text of the same output verbatim is shown as `(= p2:L4-6)`
                (rc.py: only within one target block, never in a reference block)
Nothing is dropped silently: every header/footer template is named in full with its pages, duplicates point to text in the same output.

  compact.py FILE.txt|FILE.pdf [-o OUT] [--stats]     OUT: the compact text (default: print it); --stats: sizes before/after
"""
import re, sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

JOIN = 6            # rows one item may join; graph_store.Text.has looks this many rows from the cited line
DUP = 60            # an item this long that repeats earlier text is shown as a pointer
EDGE = 2            # rows at the top and bottom of a page that may be furniture
PDF_LOC = re.compile(r"p(\d+):L(\d+)$")
MARKER = re.compile(r"^(?:[•▪◦‣●○■□►✓✔*·–—-]\s|\(?\d+(?:\.\d+)*[.)]?\s|\(?[a-zA-Z][.)]\s|[A-ZÇĞİÖŞÜ]{2,}[-_.]?[A-Z]?\.?\d)")
LEADER = re.compile(r"\s*(?:\.{4,}|(?:\. ){3,}\.?|…{2,}|·{3,}|(?:_ ?){4,}|(?:- ?){5,}|(?:= ?){4,})\s*")
WORD = re.compile(r"[^\W\d_]+")
END = re.compile(r"[.:;!?]$")
NUMBER = re.compile(r"(?<![\w.,])\d{1,4}(?![\w]|[.,]\d)")          # a page number: not part of "v2.1", "1,5" or "A12"


def shrink(text):
    """Dot leaders and fill lines -> a short mark."""
    def mark(m):
        s = m.group(0).strip()
        return " … " if s[0] in ".…·" else f" {s[0] * 3} "
    return re.sub(r"\s{2,}", " ", LEADER.sub(mark, text)).strip()


def page_of(loc):
    m = PDF_LOC.match(loc)
    return int(m.group(1)) if m else None


def furniture(rows):
    """{row index: template} of running headers/footers. The page number may differ (`Page 3 of 40` -> `Page # of 40`); any other
    difference keeps the row shown, so a header that says v1.1 on one page and v1.2 elsewhere stays visible where it differs."""
    pages = {}
    for i, (loc, _) in enumerate(rows):
        p = page_of(loc)
        if p is not None:
            pages.setdefault(p, []).append(i)
    if len(pages) < 3:
        return {}
    edges = {p: set(ix[:EDGE] + ix[-EDGE:]) for p, ix in pages.items()}
    offsets = Counter()          # printed page number = page - offset (a cover without a number shifts it)
    for p, ix in edges.items():
        offsets.update({p - int(n) for i in ix for n in NUMBER.findall(rows[i][1])})
    shift = next((o for o, c in offsets.most_common(1) if c >= len(pages) / 2), None)

    def template(p, text):
        # only the first: on the last page of "Page 6 of 6" the total is the same number
        return re.sub(NUMBER.pattern.replace(r"\d{1,4}", str(p - shift)), "#", text, count=1) if shift is not None else text

    keys = {i: template(p, rows[i][1].strip()) for p, ix in edges.items() for i in ix}
    seen = Counter(k for k in {(p, keys[i]) for p, ix in edges.items() for i in ix})
    count = Counter()
    for (_, k) in seen:
        count[k] += 1
    need = max(3, len(pages) / 2)
    found = {i: k for i, k in keys.items() if count[k] >= need and k}

    def continues(i):          # the tail of a paragraph (starts in lower case after a line without a sentence end) is body text
        return i > 0 and rows[i][1][:1].islower() and not END.search(rows[i - 1][1])

    out = {}
    for ix in pages.values():          # furniture runs from the page edge inwards without a gap
        for run in (ix[:EDGE], ix[::-1][:EDGE]):
            for i in run:
                if i not in found or continues(i):
                    break
                out[i] = found[i]
    return out


class View:
    """Items of one extracted document: {first, last, loc, label, text} with first/last row indices (inclusive).
    breaks: rows that start an item; keep: rows that are never furniture (section starts: a chapter title may also be the header)."""

    def __init__(self, rows, breaks=(), keep=()):
        self.rows = rows
        self.breaks = set(breaks) | set(keep)
        self.furniture = {i: k for i, k in furniture(rows).items() if i not in set(keep)}
        body = [t for i, (l, t) in enumerate(rows) if i not in self.furniture and PDF_LOC.match(l) and " | " not in t]
        lens = sorted(len(t) for t in body)
        self.full = 0.8 * lens[int(len(lens) * 0.75)] if lens else 0          # a line this long is wrapped, not a paragraph end
        self.vocab = {w.lower() for t in body for w in WORD.findall(t)}
        self._items = None

    def joins(self, prev, i):
        loc, text = self.rows[i]
        ploc, ptext = self.rows[prev]
        return (i not in self.breaks and PDF_LOC.match(loc) and page_of(loc) == page_of(ploc) and " | " not in text and " | " not in ptext
                and len(ptext) >= self.full and not ptext.endswith(":") and not MARKER.match(text))

    def glue(self, a, b):
        m = re.search(r"([^\W\d_]+)-$", a)
        if m and b[:1].islower():
            w = re.match(r"[^\W\d_]+", b)
            if w and (m.group(1) + w.group(0)).lower() in self.vocab:
                return a[:-1] + b
            return a + b
        return f"{a} {b}"

    def items(self):
        if self._items is not None:
            return self._items
        out, cur = [], None
        for i, (loc, text) in enumerate(self.rows):
            if i in self.furniture:
                continue
            if cur and i == cur["last"] + 1 and cur["last"] - cur["first"] + 1 < JOIN and self.joins(cur["last"], i):
                cur["text"] = self.glue(cur["text"], text); cur["last"] = i
                continue
            cur = {"first": i, "last": i, "text": text}
            out.append(cur)
        for it in out:
            first, last = self.rows[it["first"]][0], self.rows[it["last"]][0]
            m, n = PDF_LOC.match(first), PDF_LOC.match(last)
            span = f"-{n.group(2)}" if m and n and it["last"] > it["first"] else ""
            it["loc"], it["label"] = first + span, (f"L{m.group(2)}" if m else first) + span
            it["text"] = shrink(it["text"])
        self._items = out
        return out

    def dropped(self, a, b):
        """Furniture rows in [a, b): {template: [pages]}."""
        out = {}
        for i, k in sorted(self.furniture.items()):
            if a <= i < b:
                out.setdefault(k, []).append(page_of(self.rows[i][0]))
        return out


def render(view, a=0, b=None, marks=None, dedupe=True):
    """The compact lines of rows [a, b): `== p<page>` when the page changes, `<label>| <text>` per item. marks {row index: line} puts
    a line (a section mark) before the item that starts at that row; a mark on a row that starts no item is printed at its place
    anyway. dedupe: an item of at least DUP characters that repeats an earlier item OF THESE ROWS is shown as `(= p2:L4-6)`."""
    b = len(view.rows) if b is None else b
    lines, page, seen = [], None, {}
    marks = {r: m for r, m in (marks or {}).items() if a <= r < b}
    for it in view.items():
        if not a <= it["first"] < b:
            continue
        p = page_of(view.rows[it["first"]][0])
        if p is not None and p != page:
            page = p; lines.append(f"== p{p}")
        lines += [f"{marks.pop(r)} (at {view.rows[r][0]})" for r in sorted(r for r in marks if r < it["first"])]          # not an item start
        if it["first"] in marks:
            lines.append(marks.pop(it["first"]))
        key = " ".join(it["text"].split())
        if dedupe and len(key) >= DUP and key in seen:
            lines.append(f"{it['label']}| (= {seen[key]})")
        else:
            seen.setdefault(key, it["loc"])
            lines.append(f"{it['label']}| {it['text']}")
    return lines + [f"{marks[r]} (at {view.rows[r][0]})" for r in sorted(marks)]


def pages(ps):
    """[2, 3, 4, 7] -> 'p2-4, p7'."""
    out, ps = [], sorted(set(p for p in ps if p is not None))
    for p in ps:
        if out and p == out[-1][1] + 1:
            out[-1][1] = p
        else:
            out.append([p, p])
    return ", ".join(f"p{x}" if x == y else f"p{x}-{y}" for x, y in out)


def furniture_note(view, a=0, b=None):
    """Every header/footer template not shown in rows [a, b), in full, with its pages."""
    d = view.dropped(a, len(view.rows) if b is None else b)
    if not d:
        return None
    return "not shown, header/footer (# = page number): " + "; ".join(f"«{k}» on {pages(ps)}" for k, ps in d.items())


def plain_size(rows):
    """Characters of the plain view (every row `L<n>| text`, a `== p<page>` line per page): the baseline of --stats."""
    return sum(len(l.split(":", 1)[-1]) + len(t) + 3 for l, t in rows) + sum(len(f"== p{p}") + 1 for p in {page_of(l) for l, _ in rows} if p)


def joined(view, a=0, b=None):
    b = len(view.rows) if b is None else b
    return any(it["last"] > it["first"] and a <= it["first"] < b for it in view.items())


def main():
    import argparse
    from id_index import parse_lines
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("-o", "--out")
    ap.add_argument("--stats", action="store_true")
    a = ap.parse_args()
    f = Path(a.file)
    if f.suffix.lower() == ".pdf":
        import extract
        pages = extract.pdf_pages(f) if extract.shutil.which("pdftotext") else (extract.pypdf_pages(f)[0] or [])
        rows = [(f"p{pi}:L{li}", l) for pi, ls in enumerate(pages, 1) for li, l in enumerate(ls, 1)]
    else:
        rows = list(parse_lines(f))
    view = View(rows)
    lines = [n for n in [furniture_note(view)] if n] + render(view)
    text = "\n".join(lines) + "\n"
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    elif not a.stats:
        sys.stdout.write(text)
    if a.stats:
        before = plain_size(rows)
        print(f"{f.name}: {len(rows)} rows -> {len(view.items())} items; {before} -> {len(text)} characters against the plain line view "
              f"({100 * (before - len(text)) // max(before, 1)}% less); {len(view.furniture)} header/footer row(s) named once, "
              f"{sum(1 for l in lines if '| (= ' in l)} repeated item(s) shown as pointers")


if __name__ == "__main__":
    import output
    output.run(main)
