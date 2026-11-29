#!/usr/bin/env python3
"""Candidate finders for checks.py (standard library only). Each returns [{"key", "loc", "text", …}] for the model to judge; they are
heuristics: a candidate is not a finding, and the model adds what they miss. Nothing here knows a document type; the word lists come
from reference/lexicon.json, reference/vague_terms.json and the selected profiles.
"""
import json, re
from collections import defaultdict
from pathlib import Path
from id_index import parse_lines, doc_stem, build_index
import param_check, section_inventory, xref_check, list_compare

REF = Path(__file__).resolve().parent.parent / "reference"
UP = "A-ZÇĞİÖŞÜ"


def lexicon():
    return json.loads((REF / "lexicon.json").read_text(encoding="utf-8"))


def fold(s):
    return s.replace("İ", "i").lower()


def words_rx(fragments):
    return re.compile(r"(?<!\w)(?:" + "|".join(fragments) + r")(?!\w)", re.I) if fragments else re.compile(r"(?!)")


def item(key, loc, text, **more):
    return {"key": key, "loc": loc, "text": " ".join(str(text).split())[:220], **more}


def sentences(files):
    """[(doc, loc, text)]; wrapped lines are joined."""
    return [(doc_stem(f), marks[0][1] if marks else "?", " ".join(s.split())) for f in files for s, marks in param_check.sentences(f) if s.strip()]


def lines(files):
    return [(doc_stem(f), loc, t.strip()) for f in files for loc, t in parse_lines(f) if t.strip()]


def under_heading(files, titles):
    """[(doc, loc, text)] of the lines inside sections whose title matches one of `titles` (subsections included)."""
    rx = re.compile("|".join(titles), re.I)
    out = []
    for f in files:
        level = None
        for loc, t in parse_lines(f):
            h = section_inventory.heading(t.strip())
            bare = not h and len(t.split()) <= 5 and rx.fullmatch(re.sub(r"^[\d.)#\s]+|[:\s]+$", "", fold(t.strip())))
            if h or bare:
                depth = h[3] if h else 1
                if rx.search(fold(h[1] if h else t)):
                    level = depth
                    continue
                if level is not None and depth <= level:
                    level = None
            if level is not None:
                out.append((doc_stem(f), loc, t.strip()))
    return out


# ---------- general checks ----------
def groups(rules, target, data):
    lex = lexicon()
    nouns = lex["groups"] + data["groups"]
    quantified = re.compile(r"(?<!\w)(" + "|".join(lex["quantifiers"]) + r")\s+(?:of\s+(?:the\s+)?)?(?:[\w-]+\s+){0,2}?(" + "|".join(nouns) + r")(?!\w)", re.I)
    bare = words_rx(lex["collective"])
    heads = lex["member_headings"] + data["member_headings"]
    listed = [re.sub(r"^[\s•*\-\d.)|]+", "", t)[:80] for _, _, t in under_heading(target, heads)] if target else []
    out = []
    for r in rules:
        if r.get("parent") or r.get("kind") == "fact":
            continue
        quote = str((r.get("source") or {}).get("quote") or r.get("quote") or "")
        m = quantified.search(quote) or bare.search(quote)
        if m:
            out.append(item(r["id"], r["id"], quote, rule=r["id"], group=m.group(0), candidates=listed[:30]))
    return out


BULLET = re.compile(r"^(?:[-•*–]|\(?\d{1,2}[.)]|\(?[a-zçğıöşü][.)])\s+(.*)$")


def lists(refs):
    cue = words_rx(lexicon()["enumeration_cues"])
    out = []
    for f in refs:
        rows = [(loc, t.strip()) for loc, t in parse_lines(f) if t.strip()]
        for i, (loc, t) in enumerate(rows):
            found = []
            if t.endswith(":") or cue.search(t):
                for _, u in rows[i + 1:]:
                    m = BULLET.match(u)
                    if not m:
                        break
                    found.append(m.group(1).rstrip(" .;,"))
            if len(found) < 2 and cue.search(t):
                sent = " ".join(u for _, u in rows[i:i + 3])
                m = re.search(r"(?:" + cue.pattern + r")[^:.]{0,60}?[:]?\s+((?:[^,.;:]{2,40}(?:,|;)\s*){1,}[^,.;:]{2,40}?(?:\s+(?:and|ve|or|veya)\s+[^,.;:]{2,40})?)[.;]", sent, re.I)
                if m:
                    found = [x.strip() for x in re.split(r",|;|\s+(?:and|ve)\s+", m.group(1)) if x.strip()]
            if len(found) >= 2:
                out.append(item(f"{doc_stem(f)}|{t}", loc, t, doc=doc_stem(f), ref_items=found))
    return out


def values(target, refs):
    known = {(o["value"], o["unit"]) for o in param_check.occurrences(refs, "reference", {})} if refs else set()
    cue = words_rx(lexicon()["justification"])
    by = defaultdict(list)
    for o in param_check.occurrences(target, "target", {}):
        if (o["value"], o["unit"]) not in known:
            by[(o["value"], o["unit"])].append(o)
    return [item(f"{v}|{u}", rows[0]["loc"], f"{v} {u}: " + rows[0]["context"], places=[f"{o['doc']} {o['loc']}" for o in rows],
                 justification_cue=any(cue.search(o["context"]) for o in rows)) for (v, u), rows in sorted(by.items())]


def reverse(target, refs, data):
    lex = lexicon()
    names = [re.escape(fold(doc_stem(f))).replace("_", r"[ _-]") for f in refs]
    cue = words_rx(lex["attribution"] + data["attribution"])
    named = re.compile(r"(?<!\w)(?:" + "|".join(names) + r")(?!\w)", re.I) if names else re.compile(r"(?!)")
    clause = re.compile(r"\b(?:Section|Article|Clause|Annex|Appendix|Madde|Bölüm|Ek)\s+(?:\d+(?:\.\d+)*|[A-Z])\b")
    own = {h[0] for f in target for _, t in parse_lines(f) if (h := section_inventory.heading(t.strip()))}
    out, seen = [], set()

    def add(doc, loc, text, why):
        if (doc, loc) not in seen:
            seen.add((doc, loc)); out.append(item(f"{doc}|{text}", loc, text, why=why))

    for doc, loc, s in sentences(target):
        if section_inventory.heading(s):
            continue
        m = cue.search(s) or named.search(fold(s))
        outside = [c.group(0) for c in clause.finditer(s) if c.group(0).split()[-1] not in own and f"Appendix {c.group(0).split()[-1]}" not in own]
        if m:
            add(doc, loc, s, m.group(0))
        elif outside:
            add(doc, loc, s, f"{outside[0]} is not a heading of the target")
    interim = words_rx([x for x in lex["attribution"] if x.startswith(("interim", "provisional", "temporary", "geçici"))])
    for f in target:          # rows of an annex whose heading announces interim / borrowed rules
        inside = False
        for loc, t in parse_lines(f):
            h = section_inventory.heading(t.strip())
            if h:
                inside = h[2] == "appendix" and bool(interim.search(t) or cue.search(t))
            elif inside and t.strip():
                add(doc_stem(f), loc, t.strip(), "row of an annex of borrowed / interim rules")
    return out


ACRONYM = re.compile(rf"(?<![\w-])([{UP}]{{2,6}})s?(?![\w]|-\d)")


def acronyms(target):
    lex = lexicon()
    rows = lines(target)
    glossary = under_heading(target, lex["glossary_headings"])
    skip = set(lex["common_abbreviations"])
    ids = {m.group(1) for _, _, t in rows for m in re.finditer(rf"([{UP}]{{1,6}})-[A-Z]?\.?\d", t)}
    text = "\n".join(t for _, _, t in rows)
    defined = {m for _, _, t in glossary for m in ACRONYM.findall(t.split(":")[0].split(" | ")[0].split(" – ")[0].split(" - ")[0])}
    out, seen = [], set()
    for doc, loc, t in rows:
        if t.isupper():          # a heading in capitals says nothing about abbreviations
            continue
        for m in ACRONYM.finditer(t):
            a = m.group(1)
            if a in seen or a in skip or a in ids:
                continue
            seen.add(a)
            expanded = re.search(rf"\(\s*{a}s?\s*\)|(?<![\w-]){a}s?\s*\((?:[^()]*\s){{1,6}}[^()]*\)", text)
            if glossary:
                if a not in defined:
                    out.append(item(f"undefined|{a}", loc, f"{a} is used but not in the glossary: {t}", kind="undefined"))
            elif not expanded or expanded.start() > text.find(t) + len(t):
                out.append(item(f"unexpanded|{a}", loc, f"{a} is not expanded at first use: {t}", kind="undefined"))
    return out


def variants(target):
    """The same concept written in different ways: known variant groups, and words that differ only by hyphen, space or capitals."""
    rows = lines(target)
    out = []
    for group in lexicon()["term_variants"]:
        found = {}
        for v in group:
            hit = next(((loc, t) for _, loc, t in rows if re.search(rf"(?<!\w){re.escape(v)}(?!\w)", fold(t))), None)
            if hit:
                found[v] = hit
        if len(found) > 1:
            out.append(item("variant|" + "|".join(sorted(found)), next(iter(found.values()))[0], "different names: " + "; ".join(f"«{v}» ({l})" for v, (l, _) in found.items()), kind="variant"))
    forms = defaultdict(dict)
    for _, loc, t in rows:
        for w in re.findall(r"(?<![\w-])[^\W\d_]+(?:-[^\W\d_]+)+(?![\w-])", t):
            forms[fold(w).replace("-", "")].setdefault(fold(w), loc)
    plain = {}
    for _, loc, t in rows:
        for w in re.findall(r"(?<![\w-])[^\W\d_]{6,}(?![\w-])", t):
            plain.setdefault(fold(w), loc)
    for k, hyphenated in forms.items():
        if k in plain:
            both = {**hyphenated, k: plain[k]}
            if not any(o["key"].startswith("variant|") and set(both) & set(o["key"].split("|")) for o in out):
                out.append(item("variant|" + "|".join(sorted(both)), plain[k], "same word, different spelling: " + "; ".join(f"«{v}» ({l})" for v, l in both.items()), kind="variant"))
    return out


def formats(target):
    """Heading capitals per level, caption punctuation per caption kind, numbering gaps."""
    out = []
    heads = defaultdict(lambda: defaultdict(list))
    for f in target:
        for loc, t in parse_lines(f):
            h = section_inventory.heading(t.strip())
            words = [w for w in re.findall(r"[^\W\d_]{4,}", h[1])] if h else []
            if h and len(words) >= 2:
                style = "ALL CAPS" if h[1].isupper() else "Title Case" if all(w[0].isupper() for w in words) else "Sentence case" if all(w[0].islower() for w in words[1:]) else "mixed"
                heads[h[3]][style].append(f"«{h[1][:40]}» ({loc})")
    for level, styles in sorted(heads.items()):
        if len(styles) > 1:
            out.append(item(f"format|heading|{level}", next(iter(styles.values()))[0].rsplit("(", 1)[1][:-1],
                            f"level-{level} headings mix styles: " + "; ".join(f"{k}: {v[0]}" for k, v in styles.items()), kind="format"))
    captions = defaultdict(lambda: defaultdict(list))
    for _, loc, t in lines(target):
        m = re.match(r"(Table|Tablo|Figure|Fig\.|Şekil)\s*[A-Z]?\d+(?:\.\d+)*\s*([:.\-–—]|\s)", t)
        if m and len(t) <= 100:
            kind = "Figure" if m.group(1) in ("Figure", "Fig.", "Şekil") else "Table"
            captions[kind][f"{m.group(1)} n{m.group(2).strip() or ' '}"].append(f"«{t[:40]}» ({loc})")
    for kind, styles in sorted(captions.items()):
        if len(styles) > 1:
            out.append(item(f"format|caption|{kind}", next(iter(styles.values()))[0].rsplit("(", 1)[1][:-1],
                            f"{kind} captions mix formats: " + "; ".join(f"{k}: {v[0]}" for k, v in styles.items()), kind="format"))
    idx = build_index(target, [("Table", re.compile(r"\b(?:Tablo|Table)\s+\d+\b")), ("Figure", re.compile(r"\b(?:Şekil|Figure|Fig\.)\s+\d+\b"))])
    gaps = xref_check.gaps(idx)
    numbers = [int(h[0]) for f in target for _, t in parse_lines(f) if (h := section_inventory.heading(t.strip())) and h[2] == "heading" and h[0].isdigit()]
    missing = sorted(set(range(1, max(numbers) + 1)) - set(numbers)) if numbers and max(numbers) < 200 else []
    if missing:
        gaps.append(f"section numbers missing: {missing}")
    return out + [item(f"format|gap|{g}", "-", f"numbering gap: {g}", kind="format") for g in gaps]


def terms(target):
    return acronyms(target) + variants(target) + formats(target)


def vague(target, data, local=None):
    words = json.loads((REF / "vague_terms.json").read_text(encoding="utf-8"))
    extra = json.loads(Path(local).read_text(encoding="utf-8")) if local and Path(local).exists() else {}
    pick = lambda k: [w for src in (words, extra) for v in (src.get(k) or {}).values() for w in v]
    duty, fuzzy, goal = words_rx(pick("obligation")), words_rx(pick("vague") + data["vague"]), words_rx(pick("goal"))
    out = []
    for doc, loc, s in sentences(target):
        if not duty.search(s):
            continue
        hits = sorted({m.group(0).lower() for m in fuzzy.finditer(s)})
        aims = sorted({m.group(0).lower() for m in goal.finditer(s)})
        if hits:
            out.append(item(f"{doc}|{s}", loc, s, why="vague: " + ", ".join(hits)))
        elif aims and not param_check.find_values(s) and not re.search(r"\d", re.sub(r"[A-Z]{1,4}-[A-Z]?\.?\d+(?:\.\d+)*", "", s)):
            out.append(item(f"{doc}|{s}", loc, s, why="goal without a criterion: " + ", ".join(aims)))
    return out


def model_file(work):
    for base in (Path.cwd(), Path(work).parent, Path(work)):
        found = sorted(base.glob(".rule-check/*/process_model.yaml"))
        if found:
            return found[0]
    return None


def outcomes(target, model=None):
    """(items, note). With a process model: its outputs and terminal steps. Without one: sentences that change something, only when
    the document reads like a process."""
    if model:
        try:
            import yaml
        except ImportError:
            return [], "process model not read: PyYAML is not available; list the outcomes by hand"
        m = yaml.safe_load(Path(model).read_text(encoding="utf-8")) or {}
        out = []
        for p in m.get("processes", []) or []:
            for s in p.get("steps", []) or []:
                results = list(s.get("outputs") or [])
                if s.get("terminal") or not s.get("next"):
                    results.append(f"end of {p.get('id')}: {s.get('action', '')}")
                out += [item(f"{s.get('id')}|{r}", str(s.get("id")), f"{r} (step {s.get('id')}: {s.get('action', '')})") for r in results]
        return out, f"from the process model {Path(model).name}"
    lex = lexicon()
    rows = sentences(target)
    signals = words_rx(lex["process_signals"])
    if sum(1 for _, _, s in rows if signals.search(s)) < 3:
        return [], "the document does not read like a process; skip this check with a reason, or add the outcomes by hand"
    verbs = words_rx(lex["outcome_verbs"])
    return [item(f"{doc}|{s}", loc, s, why=m.group(0)) for doc, loc, s in rows if (m := verbs.search(s))][:60], "sentences that produce or change something"


EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
NAME = re.compile(rf"(?<![\w])[{UP}][a-zçğıöşü]{{1,15}}\s[{UP}][a-zçğıöşü]{{1,20}}(?![\w])")
RECORD = re.compile(rf"(?<![\w-])[{UP}]{{2,6}}[-/]?\d{{4,}}(?![\w])")
DATE = re.compile(r"(?<![\d.])(?:\d{1,2}[./]\d{1,2}[./]\d{4}|\d{4}-\d{2}-\d{2})(?![\d])")
MONEY = re.compile(r"(?:€|\$|₺)\s*\d[\d.,]*|\d[\d.,]*\s*(?:€|EUR|USD|TL)(?!\w)")


def examples(target):
    """The same example person or record next to different values of one kind."""
    seen = defaultdict(lambda: defaultdict(dict))
    for doc, loc, t in lines(target):
        keys = set(NAME.findall(t)) | set(RECORD.findall(t))
        found = {"e-mail": EMAIL.findall(t), "date": DATE.findall(t), "amount": [" ".join(x.split()) for x in MONEY.findall(t)], "record": RECORD.findall(t)}
        for k in keys:
            for kind, vals in found.items():
                if len(vals) == 1 and vals[0] != k:
                    seen[k][kind].setdefault(vals[0], loc)
    out = []
    for k, kinds in sorted(seen.items()):
        for kind, vals in sorted(kinds.items()):
            if len(vals) > 1:
                out.append(item(f"{k}|{kind}", next(iter(vals.values())), f"«{k}» appears with different {kind} values: " + "; ".join(f"{v} ({l})" for v, l in vals.items())))
    return out


# ---------- scanners the profiles parametrise ----------
def pattern(target, spec):
    select = re.compile(spec["select"], re.I)
    out = []
    for doc, loc, s in sentences(target):
        if section_inventory.heading(s) or not select.search(s):
            continue
        lacks = [name for name, rx in spec.get("lacking", {}).items()
                 if not (param_check.find_values(s) if rx == "@value" else re.search(rx, s, re.I))]
        flags = [name for name, rx in spec.get("flags", {}).items() if re.search(rx, s, re.I)]
        why = (["lacks " + ", ".join(lacks)] if lacks else []) + (["flags: " + ", ".join(flags)] if flags else [])
        out.append(item(f"{doc}|{s}", loc, s, why="; ".join(why) or "selected"))
    return out


def matrix(target, spec):
    rx = re.compile(spec["ids"])
    inside = under_heading(target, [spec["section"]])
    everywhere = {}
    for _, loc, t in lines(target):
        for m in rx.finditer(t):
            everywhere.setdefault(m.group(0), loc)
    if not everywhere:
        return []
    if not inside:
        return [item("matrix|none", "-", f"no traceability section, but the document has {len(everywhere)} IDs (e.g. {', '.join(list(everywhere)[:5])})")]
    listed = {m.group(0) for _, _, t in inside for m in rx.finditer(t)}
    return [item(f"matrix|{i}", loc, f"{i} is not in the traceability matrix") for i, loc in everywhere.items() if i not in listed]


MONTH = {m: n % 12 + 1 for n, m in enumerate("january february march april may june july august september october november december".split())}
MONTH.update({m[:3]: n for m, n in list(MONTH.items())})
MONTH.update({m: n for n, m in enumerate("ocak şubat mart nisan mayıs haziran temmuz ağustos eylül ekim kasım aralık".split(), 1)})
MONTH_ALT = "|".join(sorted(MONTH, key=len, reverse=True))
ONE_DATE = (rf"(?:(?P<{{p}}d1>\d{{{{1,2}}}})[./](?P<{{p}}m1>\d{{{{1,2}}}})[./](?P<{{p}}y1>\d{{{{4}}}})|(?P<{{p}}y2>\d{{{{4}}}})-(?P<{{p}}m2>\d{{{{2}}}})-(?P<{{p}}d2>\d{{{{2}}}})|"
            rf"(?P<{{p}}m3>\d{{{{1,2}}}})/(?P<{{p}}y3>\d{{{{4}}}})|(?:(?P<{{p}}d4>\d{{{{1,2}}}})\s+)?(?P<{{p}}n4>{MONTH_ALT})\.?\s+(?P<{{p}}y4>\d{{{{4}}}})|(?P<{{p}}y5>(?:19|20)\d{{{{2}}}}))")
STYLE = {"1": "dd.mm.yyyy", "2": "yyyy-mm-dd", "3": "mm/yyyy", "4": "Month yyyy", "5": "yyyy"}
RANGE = re.compile(r"(?<![\w./-])" + ONE_DATE.format(p="a") + r"(?:\s*(?:-|–|—|to|until|ile)\s*(?:" + ONE_DATE.format(p="b") + r"|(?P<now>present|current|now|today|halen|günümüz|devam)))?(?![\w/])", re.I)


def read_date(m, p):
    for n in "12345":
        y = m.groupdict().get(f"{p}y{n}")
        if y:
            month = m.groupdict().get(f"{p}m{n}")
            if n == "4":
                month = MONTH[fold(m.group(f"{p}n4"))]
            day = m.groupdict().get(f"{p}d{n}")
            return (int(y), int(month or 0), int(day or 0)), STYLE[n]
    return None, None


def dates(target, spec=None):
    styles, ranges, out = {}, [], []
    for doc, loc, t in lines(target):
        for m in RANGE.finditer(t):
            a, sa = read_date(m, "a"); b, sb = read_date(m, "b")
            for d, s in ((a, sa), (b, sb)):
                if s and s != "yyyy":
                    styles.setdefault(s, f"{m.group(0).strip()} ({loc})")
            if b or m.group("now"):
                ranges.append((a, b or (9999, 12, 31), loc, m.group(0).strip()))
    if len(styles) > 1:
        out.append(item("dates|formats", "-", "more than one date format: " + "; ".join(f"{k}: {v}" for k, v in styles.items())))
    for a, b, loc, text in ranges:
        if b < a:
            out.append(item(f"dates|reversed|{text}", loc, f"the range ends before it starts: {text}"))
    for i, (a, b, loc, text) in enumerate(ranges):
        for c, d, loc2, other in ranges[i + 1:]:
            if a <= b and c <= d and max(a, c) < min(b, d) and len(out) < 30:
                out.append(item(f"dates|overlap|{text}|{other}", loc, f"overlapping ranges: {text} ({loc}) and {other} ({loc2})"))
    starts = [a for a, *_ in ranges]
    if len(starts) > 2 and starts != sorted(starts) and starts != sorted(starts, reverse=True):
        out.append(item("dates|order", ranges[0][2], "ranges are in neither chronological nor reverse order: " + "; ".join(r[3] for r in ranges[:8])))
    return out


def require(target, spec):
    text = "\n".join(t for _, _, t in lines(target))
    return [item(f"require|{name}", "-", f"no {name} found") for name, rx in spec["require"].items() if not re.search(rx, text, re.I)]


def length(target, spec):
    rows = lines(target)
    pages = {(d, l.split(":")[0]) for d, l, _ in rows if re.match(r"p\d+:", l)}
    words = sum(len(t.split()) for _, _, t in rows)
    extra = ""
    if spec.get("section"):
        part = under_heading(target, [spec["section"]])
        extra = f"; section «{spec['section']}»: {sum(len(t.split()) for _, _, t in part)} words"
    return [item("length", "-", (f"{len(pages)} page(s), " if pages else "page count unknown (not a PDF), ") + f"{words} words{extra}: compare with the limits and the required format")]


def spelling(target, spec):
    out = []
    for official, wrong in spec["official"].items():
        for w in wrong:
            hit = next(((loc, t) for _, loc, t in lines(target) if re.search(rf"(?<![\w./@-]){re.escape(w)}(?![\w/@-]|\.\w)", t)), None)
            if hit:
                out.append(item(f"spelling|{w}", hit[0], f"«{w}» (official: {official}): {hit[1]}"))
    return out


def refs(target, spec):
    rows = lines(target)
    out = []
    for pair in spec["pairs"]:
        define, cite = re.compile(pair["define"]), re.compile(pair["cite"], re.I)
        defined, cited = {}, {}
        for _, loc, t in rows:
            d = define.search(t)
            if d:
                defined.setdefault(d.group(1), []).append(loc)
            for m in cite.finditer(t):
                if d and m.start() < d.end():
                    continue
                for part in re.split(r"\s*,\s*", m.group(1)):
                    a, _, b = re.sub("–", "-", part).partition("-")
                    for k in (range(int(a), int(b) + 1) if b and a.isdigit() and b.strip().isdigit() else [a.strip()]):
                        cited.setdefault(str(k), loc)
        k = pair["kind"]
        if not defined and not cited:
            continue
        out += [item(f"refs|{k}|missing|{n}", loc, f"{k} {n} is cited but does not exist") for n, loc in cited.items() if n not in defined]
        if pair.get("uncited", True):
            out += [item(f"refs|{k}|uncited|{n}", locs[0], f"{k} {n} is never cited in the text") for n, locs in defined.items() if n not in cited]
        out += [item(f"refs|{k}|double|{n}", locs[1], f"{k} {n} is defined {len(locs)} times: {', '.join(locs)}") for n, locs in defined.items() if len(locs) > 1]
    return out


def defined_terms(target, spec=None):
    rows = lines(target)
    text = "\n".join(t for _, _, t in rows)
    found = set(re.findall(rf"[\"“]([{UP}][\w -]{{2,40}}?)[\"”]\s*(?:means|refers to|shall mean|ifade eder)|\(\s*(?:the\s+|hereinafter\s+)?[\"“]([{UP}][\w -]{{2,40}}?)[\"”]\s*\)", text))
    terms_ = {a or b for a, b in found}
    terms_ |= {m.group(1) for _, _, t in under_heading(target, lexicon()["glossary_headings"]) if (m := re.match(rf"^[\"“]?([{UP}][\w -]{{2,40}}?)[\"”]?\s*(?::|–| - |\bmeans\b)", t))}
    out = []
    for term in sorted(terms_):
        hit = next(((loc, t) for _, loc, t in rows if re.search(rf"(?<![\w\"“]){re.escape(term.lower())}(?![\w])", t)), None)
        if hit:
            out.append(item(f"term|{term}", hit[0], f"defined term «{term}» used as «{term.lower()}»: {hit[1]}"))
    return out


def headings(target, spec=None):
    found = [h[1] for f in target for _, t in parse_lines(f) if (h := section_inventory.heading(t.strip()))]
    return [item("headings", "-", "sections found: " + ("; ".join(found) or "(no numbered or marked headings: list them by reading)") + " — compare with the required ones")]


PROFILE_SCANNERS = {"pattern": pattern, "matrix": matrix, "dates": dates, "require": require, "length": length, "variants": spelling,
                    "refs": refs, "acronyms": lambda t, s: acronyms(t), "defined-terms": defined_terms, "headings": headings, "manual": lambda t, s: []}
