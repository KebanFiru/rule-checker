#!/usr/bin/env python3
"""Checks of the document graph itself (integrity, coverage, blocks read: the `graph` gate) and the graph queries that make five checks
deterministic (standard library only):
  examples  the same example entity with different properties on its `shows` edges
  groups    the actors of a rule about a group, and which of them has a `performs` edge for it
  lists     the members of a reference list against the members of the target list that `traces-to` it
  reverse   `traces-to` edges that end in no real node of a reference
  params    the values the graph binds to one parameter name (used by param_check.py)
A query only adds candidates or hints; the verdicts are still judged against the text (checks.py).
"""
import re
from collections import defaultdict
from pathlib import Path
import depth, graph_build, list_compare, scanners
from graph_store import (Graph, Text, QUOTE_WORDS, flat, fold, loc_of, where, types, folder_of, meta as read_meta, texts, read_json,
                         sha, GRAPH_FILE, POINTER)

BLOCK = 20
SHOWN = 12
SELF = ("section",)          # nodes that do not count as content of a page or heading
LOCATION = re.compile(r"\bp\.?\s?\d+|\bP\d+\b|\bT\d+R\d+\b|\bL\d+\b|§\s?\d|\b(?:page|sayfa|section|bölüm|madde|article|clause)\s+\d|\b(?-i:[A-Z]{1,4})-[A-Z]?\.?\d+", re.I)
OWN_ROWS = re.compile(r"\b(?:RC-)?(?:R|F|TBD|IF|CK|SD)-\d+")
GRAPH_WORD = re.compile(r"\bgraph(?:\.jsonl)?\b|\bgraf(?:ta|a|tan|ın)?\b", re.I)


def scope_of(rule):
    """Words of the rule's scope: they only rank nodes a keyword already matched ("screens" alone would match every screen)."""
    scope = fold(rule.get("scope", ""))
    return [] if scope in ("whole document", "all", "tüm belge") else re.findall(r"[^\W\d_]{5,}", scope)


def keywords_of(rule):
    from matrix import keywords
    words = keywords(rule)
    return [w for w in dict.fromkeys(fold(w) for w in words) if not (w.isdigit() and len(w) < 2)]


def hits(words, text):
    low = fold(text)
    return [w for w in words if (w if len(w) < 6 else w[:max(5, len(w) - 2)]) in low]


def haystack(n):
    attrs = " ".join(f"{k} {v}" for k, v in n["attrs"].items() if k not in ("model", "origin", "defined_at", "number", "level"))
    return f"{n['id']} {n['label']} {attrs} {n['src'].get('quote', '')}"


# ---------- integrity and coverage ----------
def integrity(g, text, node_types, edge_types):
    """(errors, warnings)."""
    errors = [f"graph.jsonl {b}" for b in g.bad] + [f"two nodes with the id {i}" for i in g.duplicates]
    warnings, codes = [], defaultdict(list)
    for what, x in [(n["id"], n) for n in g.nodes.values()] + [(f"{e['from']} -{e['type']}-> {e['to']}", e) for e in g.edges.values()]:
        src = x.get("src") or {}
        if not src.get("doc") or (str(src.get("lines", "-")) != "-" and not str(src.get("quote", "")).strip()):
            errors.append(f"no source: {what}")
        elif len(str(src.get("quote", "")).split()) > QUOTE_WORDS:
            errors.append(f"quote longer than {QUOTE_WORDS} words: {what}")
        elif not text.has(src):
            errors.append(f"source not in the text ({where(src)}): {what}")
    for n in g.nodes.values():
        if n["type"] not in node_types:
            errors.append(f"unknown node type {n['type']!r}: {n['id']}")
        if n["attrs"].get("code") and n["src"].get("doc"):
            codes[(n["src"]["doc"], n["attrs"]["code"])].append(n["id"])
        if n["attrs"].get("undefined"):
            warnings.append(f"referred to but not defined: {n['id']} ({where(n['src'])})")
    errors += [f"the same ID {code} on two nodes of {doc}: {', '.join(ids)}" for (doc, code), ids in sorted(codes.items()) if len(ids) > 1]
    for e in g.edges.values():
        label = f"{e['from']} -{e['type']}-> {e['to']}"
        if e["type"] not in edge_types:
            errors.append(f"unknown edge type: {label}")
        errors += [f"dangling edge, no node {end}: {label}" for end in (e["from"], e["to"]) if end not in g.nodes]
        if e["type"] == "contradicts" and not str(e["attrs"].get("finding", "")).strip():
            errors.append(f"contradicts is only for a verified contradiction, name it in attrs.finding: {label}")
    return sorted(set(errors)), sorted(warnings)


def coverage(g, text, info):
    """{gap key: what is not connected}."""
    gaps = {}
    covered = defaultdict(set)
    for n in g.nodes.values():
        if n["type"] not in SELF and n["src"].get("page"):
            covered[n["src"]["doc"]].add(n["src"]["page"])
    for e in g.edges.values():
        if e["src"].get("page") and g.nodes.get(e["to"], {}).get("type") not in SELF:
            covered[e["src"]["doc"]].add(e["src"]["page"])
    for doc, rows in sorted(text.rows.items()):
        pages = sorted({int(m.group(1)) for loc, _ in rows if (m := re.match(r"p(\d+):", loc))})
        gaps.update({f"page:{doc}:{p}": "no node on this page" for p in pages if p not in covered[doc]})
    linked = {x for e in g.edges.values() for x in (e["from"], e["to"])}
    codes = defaultdict(list)
    for n in g.nodes.values():
        if n["attrs"].get("code"):
            codes[(n["src"]["doc"], n["attrs"]["code"])].append(n["id"])
    for doc, defined in sorted(info.get("defined_ids", {}).items()):
        for code in defined:
            ids = codes.get((doc, code), [])
            if not ids or not set(ids) & linked:
                gaps[f"id:{doc}:{code}"] = "defined ID without a connected node"
    used = {e["from"] for e in g.edges.values()}
    used |= {e["to"] for e in g.edges.values() if g.nodes.get(e["from"], {}).get("type") not in SELF}
    for n in g.of_type("section"):
        if n["id"] not in used:
            gaps[f"section:{n['id']}"] = f"heading «{n['label'][:50]}» has nothing connected to it"
    return gaps


def open_blocks(info):
    """{block number: [section ids still to be read]}: blocks of 20 sections in document order."""
    read = info.get("sections_read", {})
    out = {}
    for i, s in enumerate(info.get("sections", [])):
        if read.get(s["id"]) != s["hash"]:
            out.setdefault(i // BLOCK + 1, []).append(s["id"])
    return out


def stale(work, info):
    out = []
    for doc, d in info.get("docs", {}).items():
        p = Path(work) / str(d.get("extracted", ""))
        if d.get("extracted") and p.is_file() and sha(p.read_bytes()) != d["text_sha"]:
            out.append(f"the extracted text of {doc} changed after the graph was built: graph.py build again")
    return out


def examine(work, folder):
    """Everything `graph.py check` and verify look at."""
    g, info = Graph.load(folder), read_meta(folder)
    text = texts(folder, info)
    node_types, edge_types, _ = types(work)
    errors, warnings = integrity(g, text, node_types, edge_types)
    errors += stale(work, info)
    model = info.get("model")
    if model and (folder / model).exists():
        errors += [f"process model and graph disagree: {d} (graph.py sync)" for d in graph_build.drift(g, folder / model)]
    elif not model and ((folder / "process_model.yaml").exists() or scanners.model_file(work)):
        errors.append("a process model exists but is not in the graph: graph.py sync [--model <process_model.yaml>]")
    gaps = coverage(g, text, info)
    justified = {k: v for k, v in info.get("gaps_justified", {}).items() if k in gaps}
    return {"graph": g, "meta": info, "errors": errors, "warnings": warnings, "gaps": gaps, "justified": justified,
            "blocks": open_blocks(info)}


def evaluate(work, results=None):
    """{summary, sections, required, errors} for gates.collect, or None when this run built no graph."""
    folder = folder_of(work)
    if folder is None:
        return None
    if not (folder / GRAPH_FILE).exists():
        return {"summary": ["- Document graph: MISSING"], "sections": [], "required": [],
                "errors": [f"the graph of this run is gone ({folder / GRAPH_FILE}): graph.py build"]}
    x = examine(work, folder)
    g, info = x["graph"], x["meta"]
    quick = depth.of(work) == "quick"          # quick: the skeleton only; what is left unread is counted in the depth line
    unjustified = {} if quick else {k: v for k, v in x["gaps"].items() if k not in x["justified"]}
    errors = [f"graph: {e}" for e in x["errors"][:SHOWN]]
    if len(x["errors"]) > SHOWN:
        errors.append(f"graph: {len(x['errors']) - SHOWN} more error(s) (graph.py check)")
    if unjustified:
        errors.append(f"graph coverage: {len(unjustified)} gap(s) without a reason (graph.py justify): "
                      + ", ".join(list(unjustified)[:SHOWN]))
    if x["blocks"] and not quick:
        errors.append(f"graph: section block(s) not read yet: {', '.join(map(str, x['blocks']))} (graph.py blocks, then graph.py add --block N)")
    for rid, v in (results or {}).items():
        said = f"{v.get('evidence', '')}"
        if GRAPH_WORD.search(said) and not LOCATION.search(OWN_ROWS.sub(" ", f"{said} {v.get('target_loc', '')}")):
            errors.append(f"{rid}: evidence points at the graph only; the graph is an index, cite the place in the text")
    total = len(info.get("sections", []))
    left = sum(len(v) for v in x["blocks"].values())
    summary = [f"- Document graph: version {info.get('version', 1)}, {len(g.nodes)} nodes, {len(g.edges)} edges; sections read "
               f"{total - left}/{total}; coverage gaps: {len(x['gaps'])} (justified {len(x['justified'])})"]
    summary += [f"- Document graph note: {n}" for n in info.get("notes", [])]
    sections = []
    if x["justified"] or x["warnings"]:
        sections = ["## Document graph"] + [f"- gap {k}: {v}" for k, v in sorted(x["justified"].items())] \
            + [f"- {w}" for w in x["warnings"][:30]] + [""]
    return {"summary": summary, "sections": sections, "required": [], "errors": errors}


# ---------- queries behind the checks ----------
def same_as(g, nid):
    """Representative of the nodes joined by same-as edges."""
    group, todo = {nid}, [nid]
    while todo:
        x = todo.pop()
        for e in g.links("same-as"):
            other = e["to"] if e["from"] == x else e["from"] if e["to"] == x else None
            if other and other not in group:
                group.add(other); todo.append(other)
    return min(group)


def example_conflicts(g):
    """[(label, attribute, {value: [places]})] where the `shows` edges of one example entity disagree."""
    seen = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    names = {}
    for e in g.links("shows"):
        n = g.nodes.get(e["to"])
        if not n or n["type"] != "example-entity":
            continue
        rep = same_as(g, n["id"])
        names[rep] = g.nodes[rep]["label"] if rep in g.nodes else n["label"]
        for k, v in e["attrs"].items():
            if k not in ("model", "assumption"):
                seen[rep][k][flat(v) or str(v)].append((str(v), e["src"]))
    out = []
    for rep, attrs in sorted(seen.items()):
        for k, values in sorted(attrs.items()):
            if len(values) > 1:
                out.append((names[rep], k, {rows[0][0]: [r[1] for r in rows] for rows in values.values()}))
    return out


def group_actors(g, rule, actor_types=()):
    """{actor label: [labels of what it performs that matches the rule]} for the actors the graph knows."""
    words = keywords_of(rule)
    out = {}
    for n in g.of_type("actor", "role", *actor_types):
        done = []
        for e in g.links("performs", source=n["id"]):
            what = g.nodes.get(e["to"])
            if what and (hits(words, haystack(what)) or hits(words, e["src"].get("quote", ""))):
                done.append(what["label"])
        out.setdefault(n["label"], [])
        out[n["label"]] += [d for d in done if d not in out[n["label"]]]
    return out


def list_pairs(g, info):
    """[(reference list node, target list node or None, compare() result or None)]."""
    roles = {doc: d["role"] for doc, d in info.get("docs", {}).items()}
    lists = g.of_type("list")
    mine = [n for n in lists if roles.get(n["src"]["doc"]) == "target"]
    out = []
    for ref in (n for n in lists if roles.get(n["src"]["doc"]) == "reference"):
        items = ref["attrs"].get("items") or []
        traced = [g.nodes[e["from"]] for e in g.links("traces-to", target=ref["id"]) if g.nodes.get(e["from"], {}).get("type") == "list"]
        best = traced[0] if traced else None
        if best is None:
            keys = {list_compare.key(i) for i in items}
            scored = [(len(keys & {list_compare.key(i) for i in n["attrs"].get("items") or []}), n["id"], n) for n in mine]
            top = max(scored, default=(0, "", None), key=lambda x: (x[0], x[1]))
            best = top[2] if top[0] * 2 >= len(keys) and top[0] else None
        result = list_compare.compare(items, best["attrs"].get("items") or []) if best else None
        out.append((ref, best, result))
    return out


def traces(g, info):
    """[(edge, ends in a real node of a reference)]."""
    refs = {doc for doc, d in info.get("docs", {}).items() if d["role"] == "reference"}
    out = []
    for e in g.links("traces-to"):
        n = g.nodes.get(e["to"])
        out.append((e, bool(n) and not n["attrs"].get("undefined") and n["src"]["doc"] in refs))
    return out


# ---------- hints for the candidate lists of checks.py ----------
def add_why(x, hint):
    x["why"] = "; ".join(p for p in (x.get("why"), hint) if p)


def hint_examples(g, info, found, make, rules):
    by = {x["key"]: x for x in found}
    for label, attr, values in example_conflicts(g):
        said = "; ".join(f"{v} ({', '.join(where(s) for s in places[:3])})" for v, places in values.items())
        x = by.get(f"{label}|{attr}")
        if x:
            add_why(x, f"graph: {said}")
        else:
            first = next(iter(values.values()))[0]
            found.append(make(f"{label}|{attr}", loc_of(first), f"«{label}» appears with different {attr} values: {said}", why="graph query"))


def hint_groups(g, info, found, make, rules):
    for x in found:
        rule = next((r for r in rules if r["id"] == x.get("rule")), None)
        actors = group_actors(g, rule, info.get("actor_types", ())) if rule else {}
        if not actors:
            add_why(x, "graph: no actor node, list the members from the text")
            continue
        none = sorted(a for a, done in actors.items() if not done)
        some = sorted(f"{a} → {done[0][:40]}" for a, done in actors.items() if done)
        add_why(x, f"graph: actors {', '.join(sorted(actors))}; performs for this rule: {'; '.join(some) or '-'}; "
                   f"NO performs edge: {', '.join(none) or '-'}")
        x["graph_actors"] = {a: done for a, done in sorted(actors.items())}


def hint_lists(g, info, found, make, rules):
    by = {(x["doc"], x["loc"]): x for x in found}
    for ref, mine, result in list_pairs(g, info):
        doc, loc = ref["src"]["doc"], loc_of(ref["src"])
        x = by.get((doc, loc))
        if x is None:
            x = make(f"{doc}|{ref['label']}", loc, ref["label"], doc=doc, ref_items=ref["attrs"].get("items") or [])
            found.append(x)
        if mine is None:
            add_why(x, "graph: no list of the target corresponds")
            continue
        add_why(x, f"graph: target list at {where(mine['src'])}: missing {result['missing']}, extra {result['extra']}")
        x["graph_target"] = {"loc": loc_of(mine["src"]), "items": mine["attrs"].get("items") or []}


def hint_reverse(g, info, found, make, rules):
    mine = {doc for doc, d in info.get("docs", {}).items() if d["role"] == "target"}
    at = defaultdict(list)
    for e, ok in traces(g, info):
        if e["src"]["doc"] in mine:
            at[loc_of(e["src"])].append((e, ok))
    for x in found:
        edges = at.pop(x["loc"], [])
        add_why(x, "graph: no traces-to edge from this place" if not edges else "graph: " + "; ".join(
            f"traces to {e['to']}" if ok else f"traces-to ends in no node of a reference ({e['to']})" for e, ok in edges))
    for loc, edges in sorted(at.items()):
        for e, ok in edges:
            if not ok:
                found.append(make(f"{e['src']['doc']}|{e['src']['quote']}", loc, e["src"]["quote"],
                                  why=f"graph: traces-to ends in no node of a reference ({e['to']})"))
                break


HINTS = {"examples": hint_examples, "groups": hint_groups, "lists": hint_lists, "reverse": hint_reverse}


def hints(step, found, work, rules, make):
    """Adds the graph's candidates and hints to the candidate list of a check; unchanged without a graph."""
    folder = folder_of(work)
    if step in HINTS and folder is not None and (folder / GRAPH_FILE).exists():
        info = {**read_meta(folder), "actor_types": types(work)[2]["actor_types"]}
        HINTS[step](Graph.load(folder), info, found, make, rules)
    return found


def parameter_values(work):
    """Parameter nodes with a name: [{doc, role, loc, value, unit, dimension, concept, context}] for param_check.py."""
    folder = folder_of(work)
    if folder is None or not (folder / GRAPH_FILE).exists():
        return []
    g, info = Graph.load(folder), read_meta(folder)
    out = []
    for n in g.of_type("parameter"):
        a, doc = n["attrs"], n["src"]["doc"]
        if a.get("name") and a.get("value") is not None and a.get("unit"):
            out.append({"role": info.get("docs", {}).get(doc, {}).get("role", "target"), "doc": doc, "loc": loc_of(n["src"]),
                        "value": str(a["value"]), "unit": a["unit"], "dimension": a.get("dimension") or a["unit"], "concept": a["name"],
                        "context": n["src"].get("quote", "")})
    return out
