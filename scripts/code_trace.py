#!/usr/bin/env python3
"""Where each rule may be implemented, and the deterministic differences between the rules and the code index (standard library only).
Candidates and differences only point; the model reads the code and judges."""
import json, re
from collections import Counter
from pathlib import Path
import list_compare, param_check, scanners
from matrix import keywords

PATTERNS = json.loads((Path(__file__).parent / "code_patterns.json").read_text(encoding="utf-8"))
PERMISSION = re.compile(r"(?<!\w)(only|may|can|allowed|permitted|authori[sz]ed|yalnızca|sadece|yetkili)(?!\w)", re.I)
FILLER = {"the", "and", "has", "have", "are", "with", "that", "this", "one", "not", "its", "from", "must", "shall", "should", "can", "may",
          "only", "for", "user", "system", "show", "shows", "get", "set", "all", "any", "than", "least", "most", "fewer", "more", "these"}
PER_RULE = 6


def stem(w):
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def words(*texts):
    """Words of texts and identifiers: camelCase and snake_case are split."""
    out = set()
    for t in texts:
        t = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(t))
        out |= {stem(w.lower()) for w in re.findall(r"[^\W\d_]{3,}", t.replace("_", " "))}
    return out - FILLER


def quote_of(rule):
    return str((rule.get("source") or {}).get("quote") or rule.get("quote") or "")


def doc_ids(rule):
    return re.findall(PATTERNS["id_refs"], quote_of(rule) + " " + str(rule.get("doc_id", "")))


def rule_words(rule):
    return words(re.sub(PATTERNS["id_refs"], " ", quote_of(rule)), *keywords(rule))


class Code:
    def __init__(self, index):
        self.files = index["files"]
        self.root = Path(index["root"])
        self.cache = {}

    def lines(self, path):
        if path not in self.cache:
            p = self.root / path
            self.cache[path] = p.read_text(encoding="utf-8", errors="replace").splitlines() if p.is_file() and not p.is_symlink() else []
        return self.cache[path]

    def at(self, path, line):
        rows = self.lines(path)
        return rows[line - 1].strip()[:120] if 0 < line <= len(rows) else ""

    def units(self):
        """Every place a rule can point at: (file, line, kind, words, symbol or None)."""
        for f in self.files:
            if f["test"]:
                continue
            p = f["path"]
            for s in f["symbols"]:
                inside = lambda rows: [x for x in rows if s["from"] <= x["line"] <= s["end"]]
                yield p, s["line"], "symbol", words(s["name"], *[r["path"] for r in inside(f["routes"])], *[u["text"] for u in inside(f["ui"])]), s["name"]
            for c in f["constants"]:
                yield p, c["line"], "constant", words(c["name"]), c["name"]
            for e in f["enums"]:
                yield p, e["line"], "list", words(e["name"], *map(str, e["items"])), e["name"]
            for u in f["ui"]:
                yield p, u["line"], "UI text", words(u["text"]), None
            for r in f["routes"]:
                yield p, r["line"], "route", words(r["path"]), None

    def id_hits(self, ids):
        return [(f["path"], x["line"], f"names {x['id']}") for f in self.files for x in f["ids"] if x["id"] in ids]


def candidates(rule, code, units, rare):
    found = [(10.0, p, n, why) for p, n, why in code.id_hits(doc_ids(rule))]
    want = rule_words(rule)
    for p, n, kind, have, _ in units:
        got = want & have
        if got:
            found.append((sum(1 / rare[w] for w in got), p, n, f"{kind}: {', '.join(sorted(got))}"))
    out, seen = [], set()
    for score, p, n, why in sorted(found, key=lambda x: (-x[0], x[1], x[2])):
        if (p, n) not in seen and len(out) < PER_RULE:
            seen.add((p, n)); out.append({"file": p, "line": n, "why": why, "text": code.at(p, n)})
    return out


def in_seconds(value, name_or_unit):
    for w in words(name_or_unit) | {stem(str(name_or_unit).lower())}:
        if w in PATTERNS["time_units"]:
            return float(value) * PATTERNS["time_units"][w]
    return None


def rule_numbers(rule):
    """[(value, unit or None)] the rule states (digits of document IDs are not values)."""
    q = re.sub(PATTERNS["id_refs"], " ", quote_of(rule))
    with_unit = [(float(v[2]), v[3]) for v in param_check.find_values(q) if re.fullmatch(r"\d+(\.\d+)?", str(v[2]))]
    return with_unit + [(float(x), None) for x in re.findall(r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])", q) if float(x) not in {v for v, _ in with_unit}]


def same_value(value, name, numbers):
    for v, unit in numbers:
        a, b = in_seconds(value, name), in_seconds(v, unit) if unit else None
        if (a == b) if a is not None and b is not None else float(value) == v:
            return True
    return False


def parameter_issues(rule, code):
    numbers = rule_numbers(rule)
    if not numbers:
        return
    want = rule_words(rule)
    for f in code.files:
        if f["test"]:
            continue
        constants = {c["name"]: c["value"] for c in f["constants"]}
        for c in f["constants"]:
            if want & words(c["name"]) and not same_value(c["value"], c["name"], numbers):
                yield "param", f"{c['name']} = {c['value']:g}; the document says {', '.join(f'{v:g}' + (f' {u}' if u else '') for v, u in numbers)}", f["path"], c["line"]
        for c in f["comparisons"]:
            if not want & words(c["name"], str(c["value"])):
                continue
            value = constants.get(c["value"]) if isinstance(c["value"], str) else c["value"]
            if value is not None and isinstance(c["value"], float) and not same_value(value, c["name"], numbers) and value not in (0, 1):
                yield "param", f"compares {c['name']} {c['op']} {value:g}; the document says {', '.join(f'{v:g}' for v, _ in numbers)}", f["path"], c["line"]
            if c["refuses"] and any(re.search(rf"(?<!\w){w}", quote_of(rule).lower()) for w in PATTERNS["exception_words"]):
                yield "block", f"the document allows an exception; the code refuses on {c['name']} {c['op']} {c['value']}", f["path"], c["line"]


def role_issues(rule, code, known):
    quote = quote_of(rule)
    if not PERMISSION.search(quote):
        return
    said = words(quote, str(rule.get("member", "")))
    roles = {r for r in known if stem(r) in said} | ({str(rule["member"]).lower()} if rule.get("member") else set())
    roles |= {m.lower() for m in re.findall(r"(?i)\bonly (?:an? |the )?(\w+)", quote)} - FILLER
    if not roles:
        return
    action = rule_words(rule) - {stem(r) for r in roles}
    scored = []
    for f in code.files:
        if f["test"]:
            continue
        for s in f["symbols"]:
            if s["kind"] != "function":
                continue
            routes = [r["path"] for r in f["routes"] if s["from"] <= r["line"] <= s["end"]]
            got = len(action & words(s["name"], *routes))
            if got:
                scored.append((got, f, s))
    best = max((x[0] for x in scored), default=0)
    for _, f, s in (x for x in scored if x[0] == best):
        checked = [x for x in f["roles"] if s["from"] <= x["line"] <= s["end"]]
        have = {r for x in checked for r in x["roles"]}
        name = f"{s['name']}: the document allows {', '.join(sorted(roles))}"
        if not checked:
            yield "role", f"{name}; no authorisation check in it", f["path"], s["line"]
        elif have and {stem(r) for r in have} != {stem(r) for r in roles}:
            yield "role", f"{name}; the code allows {', '.join(sorted(have))}", f["path"], checked[0]["line"]


def rule_items(rule):
    """The set a rule enumerates: "items" of the register, else what follows a colon (three or more comma-separated items)."""
    if rule.get("items"):
        return [str(x) for x in rule["items"]]
    m = re.search(r":\s*([^:.;]+)", quote_of(rule))
    parts = [x.strip(" «»\"'") for x in re.split(r",|\band\b|\bor\b|\bve\b|\bveya\b", m.group(1))] if m else []
    parts = [x for x in parts if x and len(x.split()) <= 4]
    return parts if len(parts) >= 3 else []


def list_issues(rule, code):
    items = rule_items(rule)
    if not items:
        return
    keys = {list_compare.key(x) for x in items}
    found = [(len(keys & {list_compare.key(x) for x in e["items"]}), f["path"], e) for f in code.files if not f["test"] for e in f["enums"]]
    for got, path, e in sorted(found, key=lambda x: -x[0])[:1]:
        if got >= 2:
            diff = list_compare.compare(items, [str(x) for x in e["items"]])
            if diff["missing"] or diff["extra"]:
                yield "list", f"{e['name']}: missing {diff['missing']}, extra {diff['extra']}", path, e["line"]


def tests_for(rule, code, cited):
    """Tests that name the rule (its id or document ID) or a symbol the verdict cites: [file:line name]."""
    names = {rule["id"], *doc_ids(rule)}
    symbols = set()
    for path, line in cited:
        for f in code.files:
            if f["path"] == path:
                inner = [s for s in f["symbols"] if s["from"] <= line <= s["end"]]
                symbols |= {min(inner, key=lambda s: s["end"] - s["from"])["name"]} if inner else set()
                symbols |= {c["name"] for c in f["constants"] + f["enums"] if c["line"] == line}
    out = []
    for f in code.files:
        if not f["test"]:
            continue
        for s in f["symbols"]:
            body = "\n".join(code.lines(f["path"])[s["from"] - 1:s["end"]])
            if any(re.search(rf"(?<![\w-]){re.escape(n)}(?!\w)", body) for n in names | symbols):
                out.append(f"{f['path']}:{s['line']} {s['name']}")
    return out


def trace(rules, index):
    code = Code(index)
    units = list(code.units())
    rare = Counter(w for *_, have, _ in units for w in have)
    known = {r for f in code.files for x in f["roles"] for r in x["roles"]}
    quantified = {g["rule"] for g in scanners.groups(rules, [], {"groups": [], "member_headings": []})}
    out = {}
    for r in rules:
        issues = []
        for kind, what, path, line in [*parameter_issues(r, code), *role_issues(r, code, known), *list_issues(r, code)]:
            iid = f"{kind}@{path}:{line}"
            if iid not in {i["id"] for i in issues}:
                issues.append({"id": iid, "kind": kind, "what": what, "at": f"{path}:{line}", "text": code.at(path, line)})
        found = candidates(r, code, units, rare)
        notes = ["it speaks of a group and has no parent/member rows: open the group first"] if r["id"] in quantified and not r.get("member") \
            and not any(x.get("parent") == r["id"] for x in rules) else []
        searched = sorted(rule_words(r)) + doc_ids(r)
        out[r["id"]] = {"candidates": found, "issues": issues, "notes": notes, "searched": searched}
    return out
