#!/usr/bin/env python3
"""The deterministic skeleton of the document graph, from the same finders the other steps use (standard library only; the process model
needs PyYAML, figures need pypdf, cell-level tables need extract.py --tables). What could not be read is returned as a note."""
import json, re
from pathlib import Path
import id_index, param_check, profiles, scanners, section_inventory
from graph_store import Graph, Text, make_src, slug, short, fold, loc_of

ACTOR_WORDS = 6
KIND_OF_PATTERN = {"Table": "table", "Figure": "figure", "Section": "section", "Annex": "section", "Equation": "requirement"}


def section_nodes(g, path, doc):
    """Section nodes and the section that owns every line: (secs, [section node id per line])."""
    rows = list(id_index.parse_lines(path))
    secs = section_inventory.scan_doc(path)
    at = {loc: i for i, (loc, _) in enumerate(rows)}
    stack, owner, starts = [], [None] * len(rows), []
    for s in secs:
        i = at.get(s["start"], 0)
        nid = f"sec:{s['id']}"
        g.node(nid, "section", f"{s['number']} {s['title']}".strip() if s["kind"] != "preamble" else s["title"],
               make_src(doc, s["start"], rows[i][1]), number=s["number"], level=s["level"])
        while stack and stack[-1][0] >= s["level"]:
            stack.pop()
        if stack and s["kind"] != "preamble":
            g.edge(stack[-1][1], "contains", nid, make_src(doc, s["start"], rows[i][1]))
        if s["kind"] != "preamble":
            stack.append((s["level"], nid))
        starts.append((i, nid))
    for k, (i, nid) in enumerate(starts):
        end = starts[k + 1][0] if k + 1 < len(starts) else len(rows)
        owner[i:end] = [nid] * (end - i)
    return rows, owner


def id_nodes(g, files, roles, work, profile, owners):
    """ID definitions become nodes, other occurrences refers-to edges from the block they stand in."""
    patterns, _ = id_index.load_patterns(None, work, profile, index=False)
    kinds = {**KIND_OF_PATTERN, **profiles.active(work, profile)["graph"]["id_types"]}
    found, node_of, block = {}, {}, {}
    for path in files:
        doc = id_index.doc_stem(path)
        found[doc] = id_index.build_index([path], patterns)
    for doc, index in found.items():
        rows, owner = owners[doc]
        at = {loc: i for i, (loc, _) in enumerate(rows)}
        for key, e in sorted(index.items()):
            kind = kinds.get(e["pattern"], "requirement")
            if not e["defs"] or kind == "section":
                continue
            d = e["defs"][0]; i = at[d["loc"]]
            nid = key if roles[doc] == "target" else f"{doc}:{key}"
            g.node(nid, kind, d["title"] or rows[i][1], make_src(doc, d["loc"], rows[i][1]), code=key, defined_at=[x["loc"] for x in e["defs"]][:8])
            node_of[(doc, key)] = nid
            g.edge(owner[i], "contains", nid, make_src(doc, d["loc"], rows[i][1]))
            block.setdefault(doc, []).append((i, nid))
    for doc, index in found.items():
        rows, owner = owners[doc]
        at = {loc: i for i, (loc, _) in enumerate(rows)}
        starts = sorted(block.get(doc, []))

        def holder(i):
            inside = [nid for j, nid in starts if j <= i and owner[j] == owner[i]]
            return inside[-1] if inside else owner[i]

        for key, e in sorted(index.items()):
            if kinds.get(e["pattern"]) == "section":
                continue
            for r in e["refs"]:
                i = at[r["loc"]]
                src = make_src(doc, r["loc"], rows[i][1])
                to = node_of.get((doc, key)) or next((node_of[(d, key)] for d in found if (d, key) in node_of), None)
                if to is None:
                    to = node_of[(doc, key)] = g.node(key if roles[doc] == "target" else f"{doc}:{key}", kinds.get(e["pattern"], "requirement"),
                                                      f"{key} (referred to, not defined)", src, code=key, undefined=True)
                if holder(i) != to:
                    g.edge(holder(i), "refers-to", to, src)
    return {doc: sorted(rows) for doc, rows in block.items()}


def holder_of(doc, loc, owners, blocks):
    rows, owner = owners[doc]
    i = next((k for k, (l, _) in enumerate(rows) if l == loc), None)
    if i is None:
        return None
    inside = [nid for j, nid in blocks.get(doc, []) if j <= i and owner[j] == owner[i]]
    return inside[-1] if inside else owner[i]


def parameter_nodes(g, files, roles, work, profile, owners, blocks):
    data = profiles.active(work, profile)
    param_check.use_units(data["units"])
    concepts, _ = param_check.load_concepts([str(p) for p in [Path(work) / "param_concepts.local.json"] if p.exists()], data)
    for path in files:
        doc = id_index.doc_stem(path)
        text = Text([path])
        for o in param_check.occurrences([path], roles[doc], concepts):
            if o["loc"] == "?":
                continue
            line = text.line(doc, o["loc"])
            src = make_src(doc, o["loc"], line)
            nid = f"param:{doc}:{o['concept'] or 'unnamed'}:{o['value']}{o['unit']}".replace(" ", "")
            g.node(nid, "parameter", f"{o['concept'] or '(unnamed)'} = {o['value']} {o['unit']}", src, name=o["concept"], value=o["value"],
                   unit=o["unit"], dimension=o["dimension"])
            holder = holder_of(doc, o["loc"], owners, blocks)
            if holder:
                g.edge(holder, "uses-param", nid, src)


def list_nodes(g, files, owners, blocks):
    for path in files:
        doc = id_index.doc_stem(path)
        for x in scanners.lists([path]):
            nid = f"list:{doc}:{x['loc']}"
            g.node(nid, "list", x["text"], make_src(doc, x["loc"], x["text"]), items=x["ref_items"])
            holder = holder_of(doc, x["loc"], owners, blocks)
            if holder:
                g.edge(holder, "contains", nid, make_src(doc, x["loc"], x["text"]))


def actor_nodes(g, files, owners, blocks, work, profile):
    heads = scanners.lexicon()["actor_headings"] + profiles.active(work, profile)["graph"]["actor_headings"]
    for path in files:
        doc = id_index.doc_stem(path)
        for _, loc, t in scanners.under_heading([path], heads):
            name = re.sub(r"^[\s•*\-\d.)|]+", "", t.split(" | ")[0].split(":")[0]).strip(" .;,")
            if not name or len(name.split()) > ACTOR_WORDS or not name[0].isupper() or section_inventory.heading(t):
                continue
            nid = f"actor:{doc}:{slug(name)}"
            g.node(nid, "actor", name, make_src(doc, loc, t))
            holder = holder_of(doc, loc, owners, blocks)
            if holder:
                g.edge(holder, "defines", nid, make_src(doc, loc, t))


def visual_nodes(g, files, extract_meta, work, profile, owners, notes):
    """Figure / table nodes of the PDF pages the visual pass looks at."""
    import visual_inventory
    types = visual_inventory.page_types(profiles.active(work, profile)["visual"])
    patterns, _ = id_index.load_patterns(None, work, profile)
    for path in files:
        doc = id_index.doc_stem(path)
        info = extract_meta.get(doc, {})
        source = Path(str(info.get("file", "")))
        if source.suffix.lower() != ".pdf":
            continue
        if not source.exists():
            notes.append(f"figures of {doc}: source PDF not found at {source}"); continue
        _, pages, _ = visual_inventory.scan_doc(source, patterns, 6, 200, types)
        rows, owner = owners[doc]
        for p in pages:
            if p["type"] == "text":
                continue
            on_page = [(i, loc, t) for i, (loc, t) in enumerate(rows) if loc.startswith(f"p{p['page']}:")]
            caption = next((x for x in on_page if p["captions"] and p["captions"][0] in x[2]), on_page[0] if on_page else None)
            src = make_src(doc, caption[1], caption[2]) if caption else {"doc": doc, "page": p["page"], "lines": "-", "quote": ""}
            kind = "table" if p["type"] == "table" else "figure"
            nid = f"{kind}:{doc}:p{p['page']}"
            g.node(nid, kind, f"{p['type']} page: {caption[2] if caption else '(no text)'}", src, visual=p["type"], ids=p["ids"][:10])
            if caption:
                g.edge(owner[caption[0]], "contains", nid, src)


def table_nodes(g, files, extract_dir_of, owners, blocks, notes):
    """One table-row node per data row, keyed by the header cells. Cells from extract.py --tables (pdfplumber) when present, else the
    ' | ' rows of the extracted text."""
    for path in files:
        doc = id_index.doc_stem(path)
        rows, owner = owners[doc]
        cells_file = extract_dir_of[doc] / f"{doc}.tables.json"
        data = json.loads(cells_file.read_text(encoding="utf-8")) if cells_file.exists() else None
        if data and data["engine"] == "pdfplumber" and data["tables"]:
            text = Text([path])
            tables = [(f"{t['page']}.{t['table']}", [(r, None) for r in t["rows"]], t["page"]) for t in data["tables"]]
        else:
            if any(loc.startswith("p") for loc, _ in rows):
                notes.append(f"cell-level tables of {doc}: " + ((data or {}).get("reason") or ("pdfplumber found no table" if data else "no <stem>.tables.json (extract.py --tables)"))
                             + "; rows come from the text layout")
            tables, run = [], []
            for loc, t in rows + [("", "")]:
                if " | " in t:
                    run.append((t.split(" | "), loc))
                    continue
                if len(run) > 1:
                    tables.append((run[0][1].replace(":", "."), run, None))
                run = []
        for name, table, page in tables:
            header = [c.strip() for c in table[0][0]]
            tid = f"table:{doc}:{name}"
            first = None
            for k, (cells, loc) in enumerate(table):
                shown = " | ".join(c for c in cells if c)
                if loc is None:
                    loc = text.find(doc, next((c for c in cells if c), ""))
                    loc = loc if loc and loc.startswith(f"p{page}:") else None
                src = make_src(doc, loc, text_at(rows, loc)) if loc else {"doc": doc, "page": page, "lines": "-", "quote": ""}
                if first is None:
                    first = loc
                    g.node(tid, "table", "table: " + " | ".join(header), src, columns=header)
                    holder = holder_of(doc, loc, owners, blocks) if loc else None
                    if holder:
                        g.edge(holder, "contains", tid, src)
                    continue
                rid = f"row:{doc}:{name}:{k}"
                g.node(rid, "table-row", shown, src, **{header[i] if i < len(header) and header[i] else f"col{i + 1}": c.strip()
                                                        for i, c in enumerate(cells) if c.strip()})
                g.edge(tid, "contains", rid, src)


def text_at(rows, loc):
    return next((t for l, t in rows if l == loc), "")


def model_nodes(g, model_path, doc, text, notes):
    """The process model as a view of the graph: process and step nodes, contains / precedes / performs edges."""
    try:
        import yaml
    except ImportError:
        notes.append("process model not imported: PyYAML is not available"); return
    model = yaml.safe_load(Path(model_path).read_text(encoding="utf-8")) or {}
    rows = text.rows.get(doc, [])

    def src_of(o):
        s = o.get("source") or {}
        quote = str(s.get("quote", ""))
        loc = text.find(doc, short(quote)) if quote else None
        if loc is None:
            loc = next((l for l, t in rows for i in s.get("ids") or [] if t.lstrip(" -•*").startswith(str(i))), None)
        if loc:
            return make_src(doc, loc, text.line(doc, loc))
        page = s.get("page") or (s.get("pages") or [None])[0]
        return {"doc": doc, "page": page, "lines": "-", "quote": ""}

    def link(kind, a, b, src):
        if a in g.nodes and b in g.nodes:
            g.edge(a, kind, b, src, model=True)

    steps = []
    for p in model.get("processes") or []:
        pid = f"process:{p.get('id')}"
        g.node(pid, "process", f"{p.get('id')} {p.get('name', '')}", src_of(p), model=True)
        for s in p.get("steps") or []:
            sid = f"step:{s.get('id')}"
            src = src_of(s)
            g.node(sid, "step", str(s.get("action", "")), src, model=True, actor=s.get("actor"))
            link("contains", pid, sid, src)
            if s.get("actor"):
                aid = next((n["id"] for n in g.of_type("actor", "role") if fold(n["label"]) == fold(s["actor"]) and n["src"]["doc"] == doc),
                           f"actor:{doc}:{slug(s['actor'])}")
                g.node(aid, "actor", str(s["actor"]), src, model=True)
                link("performs", aid, sid, src)
            steps.append((s, src))
    for s, src in steps:
        for n in model_next(s):
            link("precedes", f"step:{s.get('id')}", f"step:{n}", src)


def model_next(step):
    return list(step.get("next") or []) + [e.get("goto") for e in step.get("on_exception") or [] if isinstance(e, dict)]


def drift(g, model_path):
    """Where the graph and process_model.yaml say different things (empty list when they agree)."""
    try:
        import yaml
    except ImportError:
        return []
    model = yaml.safe_load(Path(model_path).read_text(encoding="utf-8")) or {}
    want_steps, want = set(), set()
    for p in model.get("processes") or []:
        for s in p.get("steps") or []:
            want_steps.add(f"step:{s.get('id')}")
            want |= {(f"step:{s.get('id')}", f"step:{n}") for n in model_next(s)}
    have_steps = {n["id"] for n in g.of_type("step")}
    have = {(e["from"], e["to"]) for e in g.links("precedes") if e["from"].startswith("step:") and e["to"].startswith("step:")}
    out = [f"step in the model but not in the graph: {x}" for x in sorted(want_steps - have_steps)]
    out += [f"step in the graph but not in the model: {x}" for x in sorted(have_steps - want_steps)]
    out += [f"order in the model but not in the graph: {a} -> {b}" for a, b in sorted(want - have) if a in have_steps and b in have_steps]
    out += [f"order in the graph but not in the model: {a} -> {b}" for a, b in sorted(have - want)]
    return out


def build(target, refs, work, profile=None, model=None):
    """(graph, notes)."""
    g, notes = Graph(), []
    files = [str(id_index.current_path(target))] + [str(id_index.current_path(r)) for r in refs]
    roles = {id_index.doc_stem(f): "target" if k == 0 else "reference" for k, f in enumerate(files)}
    dirs = {id_index.doc_stem(f): Path(f).parent for f in files}
    extract_meta = {}
    for doc, folder in dirs.items():
        p = folder / f"{doc}.json"
        extract_meta[doc] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    owners = {id_index.doc_stem(f): section_nodes(g, f, id_index.doc_stem(f)) for f in files}
    blocks = id_nodes(g, files, roles, work, profile, owners)
    parameter_nodes(g, files, roles, work, profile, owners, blocks)
    list_nodes(g, files, owners, blocks)
    actor_nodes(g, files, owners, blocks, work, profile)
    visual_nodes(g, files, extract_meta, work, profile, owners, notes)
    table_nodes(g, files, dirs, owners, blocks, notes)
    if model:
        doc = id_index.doc_stem(files[0])
        model_nodes(g, model, doc, Text(files), notes)
    return g, notes
