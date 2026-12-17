#!/usr/bin/env python3
"""Candidates a script can close by itself (standard library only): verdict «ok-auto» with the evidence that closed it. Used by checks.py.

  closers.py list work/checks/<step>.json      which items of a scanned check close by themselves, and why

Every rule errs towards leaving the candidate to the model: a candidate is closed only when the text itself decides it. The closures are
recomputed whenever the checks are evaluated (never taken from a file), listed in the report and sampled by the self-audit.
  reverse     every section / ID the sentence names exists in the reference, is not also a heading of the target, and every number+unit of
              the sentence occurs in the reference
  values      the sentence states an explicit assumption / source, or the reference has the same quantity in another unit (1 week = 7 days)
  terms       an abbreviation the reference defines or expands
  pattern     (profile checks that list what a statement may lack) nothing but a condition is lacking, nothing is flagged, no vague word;
              or the sentence is no requirement statement (no ID, no shall/must, no value, nothing flagged);
              or a quality requirement with a measure names the ID of the statement
  groups      the register already has the sub-rules of the rule
  outcomes    the sentence is itself a numbered step of an ID block (it is the step that produces the outcome)
"""
import json, re, sys
from pathlib import Path
import param_check, scanners, section_inventory
from id_index import parse_lines, doc_stem

CLAUSE = re.compile(r"\b(?:Section|Article|Clause|Annex|Appendix|Madde|Bölüm|Ek)\s+(\d+(?:\.\d+)*|[A-Z])\b", re.I)
ANY_ID = re.compile(r"(?<![\w-])[A-ZÇĞİÖŞÜ]{1,6}-[A-Z]?\.?\d+(?:\.\d+)*(?![\w-])")
EXPLICIT = re.compile(r"(?<!\w)(?:assum\w+|source\s*:|rationale|because|measured|estimated from|gerekçe\w*|varsayım\w*|kaynak\s*:|çünkü)", re.I)
STEP = re.compile(r"^\s*(?:\d{1,2}[.)]\s+\S|(?:[A-Z]{1,4}-)?\d+(?:\.\d+){2,}[.)]?\s+\S)")
CONVERT = {("week", "day"): 7, ("day", "hour"): 24, ("hour", "minute"): 60, ("minute", "second"): 60, ("year", "month"): 12}


def fold(s):
    return str(s).replace("İ", "i").lower()


class Context:
    def __init__(self, target, refs, rules):
        self.target, self.refs, self.rules = [str(f) for f in target], [str(f) for f in refs], rules
        rows = lambda files: [(stem, loc, t) for f in files if Path(f).exists() for stem in [doc_stem(f)] for loc, t in parse_lines(f)]
        self.target_rows, self.ref_rows = rows(self.target), rows(self.refs)
        self.ref_text = "\n".join(t for _, _, t in self.ref_rows)
        heads = lambda rs: {h[0] for _, _, t in rs if (h := section_inventory.heading(t.strip()))}
        self.target_heads, self.ref_heads = heads(self.target_rows), heads(self.ref_rows)
        self.ref_values = {(o["value"], o["unit"]) for o in param_check.occurrences(self.refs, "reference", {})} if self.refs else set()
        words = json.loads((scanners.REF / "vague_terms.json").read_text(encoding="utf-8"))
        pick = lambda k: [w for v in (words.get(k) or {}).values() for w in v]
        self.duty, self.vague = scanners.words_rx(pick("obligation")), scanners.words_rx(pick("vague"))
        self.measured = self._measured()
        self.at, self.places = {}, {}
        for i, (d, loc, t) in enumerate(self.target_rows):
            self.at[(d, loc)] = i
            self.places.setdefault(loc, (i, t))

    def _measured(self):
        """ID named by a quality requirement line that gives a number -> that requirement's ID."""
        out = {}
        for _, _, t in self.target_rows:
            m = re.match(r"\s*((?:QR|NFR)-[A-Z]?\.?\d+(?:\.\d+)*)\b(.*)", t)
            if m and (param_check.find_values(m.group(2)) or re.search(r"\d\s*%", m.group(2))):
                for other in ANY_ID.findall(m.group(2)):
                    out.setdefault(other, m.group(1))
        return out

    def block_of(self, loc):
        """The ID line the place stands under (nearest above, same document, within 12 lines)."""
        doc, _, at = str(loc).rpartition(" ")
        i = self.at.get((doc, at)) if doc else self.places.get(at, (None, ""))[0]
        if i is None:
            return None
        for j in range(i, max(-1, i - 12), -1):
            m = ANY_ID.match(self.target_rows[j][2].strip())
            if m:
                return m.group(0)
        return None

    def line(self, loc):
        return self.places.get(loc, (0, ""))[1]


def reverse(item, ctx, spec):
    if str(item.get("why", "")).startswith("row of an annex"):
        return None
    text = item["text"]
    clauses = [m.group(1) for m in CLAUSE.finditer(text)]
    ids = ANY_ID.findall(text)
    own = {m.group(0) for _, _, t in ctx.target_rows if (m := ANY_ID.match(t.strip()))}          # IDs the target defines are not attributions
    ids = [i for i in ids if i not in own]
    if not clauses and not ids:
        return None
    for c in clauses:
        key = c if c in ctx.ref_heads else f"Appendix {c}" if f"Appendix {c}" in ctx.ref_heads else None
        if key is None or c in ctx.target_heads or f"Appendix {c}" in ctx.target_heads:
            return None
    if any(not re.search(rf"(?<![\w-]){re.escape(i)}(?![\w-]|\.\d)", ctx.ref_text) for i in ids):
        return None
    for v in param_check.find_values(text):
        if not re.search(rf"(?<![\d.]){re.escape(str(v[2]))}(?![\d.])", ctx.ref_text):
            return None
    return "named in the reference: " + ", ".join([*(f"section {c}" for c in clauses), *ids])


def values(item, ctx, spec):
    m = re.match(r"([\d.]+) (\w+): (.*)", item["text"])
    if not m:
        return None
    number, unit, context = m.group(1), m.group(2), m.group(3)
    if len(item.get("places", [])) == 1 and EXPLICIT.search(context):
        return "the sentence states its basis: " + EXPLICIT.search(context).group(0)
    try:
        n = float(number)
    except ValueError:
        return None
    for (big, small), k in CONVERT.items():
        for value, other in ctx.ref_values:
            try:
                x = float(value)
            except (TypeError, ValueError):
                continue
            if (unit.startswith(big) and other.startswith(small) and n * k == x) or (unit.startswith(small) and other.startswith(big) and x * k == n):
                return f"the reference has the same quantity as {value} {other}"
    return None


def terms(item, ctx, spec):
    m = re.match(r"([A-ZÇĞİÖŞÜ]{2,6}) is (?:used but not in the glossary|not expanded)", item["text"])
    if not m:
        return None
    a = m.group(1)
    if re.search(rf"\(\s*{a}s?\s*\)|(?<![\w-]){a}s?\s*\((?:[^()]*\s){{1,6}}[^()]*\)|(?m:^{a}\s*[:|–-]\s*\S)", ctx.ref_text):
        return f"{a} is defined or expanded in the reference"
    return None


def pattern(item, ctx, spec):
    if not spec.get("lacking"):          # a check that only selects places to look at (e.g. multiplicities) closes nothing
        return None
    why, text = str(item.get("why", "")), item["text"]
    flagged, lacking = "flags:" in why, re.match(r"lacks ([^;]+)", why)
    lacks = {x.strip() for x in lacking.group(1).split(",")} if lacking else set()
    if flagged or ctx.vague.search(text):
        return None
    if not lacks - {"condition"}:
        return "number/measure and verification stated, no vague or flagged word"
    ident = ANY_ID.search(text)
    block = ctx.block_of(item["loc"])
    named = next((i for i in [*ANY_ID.findall(text), block] if i and i in ctx.measured), None)
    if named:
        return f"{ctx.measured[named]} gives a measure for {named}"
    if not ident and not block and not ctx.duty.search(text) and not param_check.find_values(text):
        return "no requirement statement: no ID, no obligation word, no value"
    return None


def groups(item, ctx, spec):
    subs = [r["id"] for r in ctx.rules if r.get("parent") == item.get("rule")]
    return f"expanded in the register: {', '.join(subs[:12])}" if subs else None


def outcomes(item, ctx, spec):
    line = ctx.line(item["loc"])
    if STEP.match(line) and ctx.block_of(item["loc"]):
        return f"it is itself a step of {ctx.block_of(item['loc'])}: «{' '.join(line.split())[:80]}»"
    return None


_CONTEXTS = {}


def context(target, refs, rules):
    """One Context per run of a script: reading the documents again for every check made a long document slow."""
    key = tuple((str(f), Path(f).stat().st_mtime_ns if Path(f).exists() else 0) for f in [*target, "|", *refs])
    if key not in _CONTEXTS:
        _CONTEXTS[key] = Context(target, refs, rules)
    _CONTEXTS[key].rules = rules
    return _CONTEXTS[key]


def closure(step, spec, item, ctx):
    """The evidence that closes this candidate, or None (the model judges it)."""
    if step.startswith("profile:"):
        return pattern(item, ctx, spec) if spec and spec.get("scanner") == "pattern" else None
    rule = {"reverse": reverse, "values": values, "terms": terms, "groups": groups, "outcomes": outcomes}.get(step)
    return rule(item, ctx, spec) if rule else None


def main():
    if len(sys.argv) != 3 or sys.argv[1] != "list":
        sys.exit(__doc__)
    data = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    for x in data["items"]:
        if x.get("auto"):
            print(f"{x['id']} {x['loc']}: {x['auto']}")


if __name__ == "__main__":
    main()
