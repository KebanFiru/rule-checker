#!/usr/bin/env python3
"""Document graph: a compact, queryable index of the target and the references (format: graph_store.py).

  graph.py build --target work/ex/target.txt --ref work/ex/ref.txt [...] [--work work] [--dir .rule-check/<doc>] [--model process_model.yaml]
                 [--from DIR]      a graph of an earlier run (graph.jsonl, graph_meta.json, text/): reused when the documents are
                                   unchanged, updated when they differ
  graph.py blocks [--block N]      the sections still to be read, 20 per block, with the nodes already there
  graph.py add part.json [--block N]      part: {"nodes": [{"id","type","label","attrs","src":{"doc","loc","quote"}}],
                                                 "edges": [{"from","to","type","attrs","src":{…}}]}; --block N marks that block as read
  graph.py check                   integrity and coverage -> work/graph_check.json (what matrix.py verify requires)
  graph.py justify part.json       {"<gap key>": "why nothing there needs a node"}
  graph.py sync                    re-read process_model.yaml into the graph (process / step nodes, precedes edges)
  graph.py query neighbors ID [--depth N] | find [--type T] [--attr k=v] | path A B | subgraph --rule R-001 [--rules work/rules.json]
  graph.py measure [--rules work/rules.json]      characters read per rule with and without the graph
The graph is an index, not evidence: read the cited places and cite them.
"""
import argparse, json, os, re, shutil, sys
from collections import deque
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import doc_diff, graph_build, graph_checks, id_index, progress, search, section_inventory
from graph_store import (Graph, Text, GRAPH_FILE, META_FILE, TEXT_DIR, POINTER, loc_of, make_src, where, types, sha, meta as read_meta,
                         texts, read_json, write_json, folder_of, short)

SEEDS, NEAR = 20, 2          # seed nodes of a rule subgraph; neighbourhood re-checked after a change
READ_AROUND = 3              # lines read before and after a node's source


def die(msg):
    sys.exit(msg)


def run_graph(work):
    folder = folder_of(work)
    if folder is None or not (folder / GRAPH_FILE).exists():
        die("no graph in this run: graph.py build --target … --ref …")
    return folder, Graph.load(folder), read_meta(folder)


# ---------- build ----------
def section_hashes(folder, text, docs):
    """[{id, hash}] of every section in document order: a section is read again only when its own lines change."""
    out = []
    for doc in docs:
        path_rows = text.rows[doc]
        secs = section_inventory.scan_doc(folder / TEXT_DIR / f"{doc}.txt")
        at = text.index[doc]
        starts = [at.get(s["start"], 0) for s in secs]
        for k, s in enumerate(secs):
            end = starts[k + 1] if k + 1 < len(secs) else len(path_rows)
            out.append({"id": f"sec:{s['id']}", "doc": doc, "start": s["start"], "end": path_rows[max(end - 1, starts[k])][0],
                        "hash": sha("\n".join(t for _, t in path_rows[starts[k]:end]))[:16]})
    return out



def describe(files, work, profile):
    """{doc: {role, file, source_sha, text_sha, extracted}}."""
    docs = {}
    for k, f in enumerate(files):
        path = id_index.current_path(f)
        doc = id_index.doc_stem(path)
        info = read_json(path.with_name(f"{doc}.json"), {})
        source = Path(str(info.get("file", "")))
        data = path.read_bytes()
        docs[doc] = {"role": "target" if k == 0 else "reference", "file": source.name or path.name,
                     "source_sha": sha(source.read_bytes()) if source.is_file() else sha(data), "text_sha": sha(data),
                     "extracted": os.path.relpath(path.resolve(), Path(work).resolve())}
    return docs


def unchanged(old, new):
    return set(old) == set(new) and all(old[d]["source_sha"] == new[d]["source_sha"] and old[d]["text_sha"] == new[d]["text_sha"] for d in new)


def model_path(folder, given):
    p = Path(given) if given else folder / "process_model.yaml"
    return p if p.exists() else None


def copy_texts(folder, files):
    (folder / TEXT_DIR).mkdir(parents=True, exist_ok=True)
    for f in files:
        path = id_index.current_path(f)
        shutil.copyfile(path, folder / TEXT_DIR / f"{id_index.doc_stem(path)}.txt")


def renamed_id(nid, renamed):
    for was, now in renamed.items():
        nid = re.sub(rf"(^|:){re.escape(was)}(?=[:#]|$)", lambda m: m.group(1) + now, nid)
    return nid


def carry_over(old, new, text, renamed):
    """Re-anchors the model's own nodes and edges of the previous graph by their quote; returns what could not be placed."""
    lost = []

    def anchor(src):
        doc = renamed.get(src["doc"], src["doc"])
        if not src.get("quote"):
            return {**src, "doc": doc} if doc in text.rows else None
        m = re.search(r"\d+", str(src.get("lines", "")))
        loc = text.find(doc, src["quote"], near=int(m.group(0)) if m else 0)
        return make_src(doc, loc, src["quote"]) if loc else None

    ids = {}          # old id -> new id: renamed document, or the same element found again under another line / page number
    for nid, n in old.nodes.items():
        ids[nid] = renamed_id(nid, renamed)
        if ids[nid] not in new.nodes and n["attrs"].get("origin") != "model":
            doc = renamed.get(n["src"]["doc"], n["src"]["doc"])
            same = [k for k, x in new.nodes.items() if (x["type"], x["label"], x["src"]["doc"]) == (n["type"], n["label"], doc)]
            ids[nid] = same[0] if len(same) == 1 else ids[nid]
    for nid, n in old.nodes.items():
        if n["attrs"].get("origin") != "model" or n["type"] == "code-symbol":          # code symbols follow their requirement, below
            continue
        src = anchor(n["src"])
        if src is None:
            lost.append(nid); continue
        if ids[nid] in new.nodes:
            new.nodes[ids[nid]]["attrs"].update(n["attrs"])
        else:
            new.nodes[ids[nid]] = {**n, "id": ids[nid], "src": src}
    for e in old.edges.values():
        if e["attrs"].get("origin") != "model":
            continue
        if e["type"] == "implemented-by":          # tied to the requirement, not to its old wording: a changed one keeps its code places
            a = ids.get(e["from"], e["from"])
            if a in new.nodes:
                src = dict(new.nodes[a]["src"])
                new.nodes.setdefault(e["to"], {**old.nodes[e["to"]], "src": src})
                new.edge(a, e["type"], e["to"], src, **e["attrs"])
            else:
                lost.append(f"{e['from']} -implemented-by-> {e['to']}")
            continue
        src = anchor(e["src"])
        a, b = ids.get(e["from"], e["from"]), ids.get(e["to"], e["to"])
        if src is None or a not in new.nodes or (b not in new.nodes and e["type"] != "traces-to"):
            lost.append(f"{e['from']} -{e['type']}-> {e['to']}"); continue
        new.edge(a, e["type"], b, src, **e["attrs"])
    return lost


def around(g, seeds, depth):
    seen = {s: 0 for s in seeds if s in g.nodes}
    near = {}
    for e in g.edges.values():
        if e["type"] == "contains" and g.nodes.get(e["from"], {}).get("type") == "section":
            near.setdefault(e["to"], set()).add(e["from"])          # up to the section, never from a section to all its content
            continue
        near.setdefault(e["from"], set()).add(e["to"])
        near.setdefault(e["to"], set()).add(e["from"])
    todo = deque(seen)
    while todo:
        x = todo.popleft()
        if seen[x] >= depth:
            continue
        for y in sorted(near.get(x, ())):
            if y in g.nodes and y not in seen:
                seen[y] = seen[x] + 1; todo.append(y)
    return seen


def changed_nodes(old_folder, old_docs, new_folder, new_docs, renamed, g, work, profile):
    """(diff summary, ids of nodes in changed lines of the new text)."""
    patterns, _ = id_index.load_patterns(None, work, profile)
    summary, touched = [], set()
    for old_doc in old_docs:
        doc = renamed.get(old_doc, old_doc)
        a, b = old_folder / TEXT_DIR / f"{old_doc}.txt", new_folder / TEXT_DIR / f"{doc}.txt"
        if doc not in new_docs or not a.exists() or not b.exists() or a.read_bytes() == b.read_bytes():
            continue
        r = doc_diff.diff(a, b, patterns)
        rows = list(id_index.parse_lines(b))
        blocks = id_index.blocks_by_id(rows, patterns)
        at = {loc: i for i, (loc, _) in enumerate(rows)}
        keys = {c["key"] for c in r["changed"] + r["added"] + r["moved"]}
        spans = [range(at[x["loc"]], at[x["loc"]] + x["nlines"]) for x in blocks if x["key"] in keys]
        spans += [range(max(0, at[x["loc"]] - 1), at[x["loc"]] + 2) for x in blocks
                  if x["key"] in {y.get("after") for y in r["removed"]} and x["loc"] in at]
        for n in g.nodes.values():
            i = at.get(loc_of(n["src"]))
            if n["src"]["doc"] == doc and n["type"] != "section" and (n["attrs"].get("code") in keys or i is not None and any(i in s for s in spans)):
                touched.add(n["id"])
        summary.append(f"{doc}: changed {len(r['changed'])}, added {len(r['added'])}, removed {len(r['removed'])}, moved {len(r['moved'])}")
        summary += [f"{doc}: removed {x['key']} ({x['loc']})" for x in r["removed"]]
    return summary, touched


def cmd_build(a):
    work = Path(a.work)
    files = [a.target] + (a.ref or [])
    docs = describe(files, work, a.profile)
    target = next(d for d, v in docs.items() if v["role"] == "target")
    folder = Path(a.dir) if a.dir else work.resolve().parent / ".rule-check" / target
    previous = Path(a.source) if a.source else folder
    previous = previous.parent if previous.is_file() else previous
    if a.source and not (previous / GRAPH_FILE).exists():
        die(f"no {GRAPH_FILE} in {previous}")
    old_meta = read_meta(previous)
    old = Graph.load(previous) if old_meta and (previous / GRAPH_FILE).exists() else None
    work.mkdir(parents=True, exist_ok=True)
    write_json(work / POINTER, {"dir": os.path.relpath(folder.resolve(), work.resolve())})
    model = model_path(folder, a.model)
    if old and unchanged(old_meta["docs"], docs):
        copy_texts(folder, files)          # same hashes: the current text is the graphed text (an uploaded graph may come without text/)
        if previous.resolve() != folder.resolve():
            old.save(folder)
        for doc, d in docs.items():
            old_meta["docs"][doc]["extracted"] = d["extracted"]
        write_json(folder / META_FILE, old_meta)
        print(f"documents unchanged (same hashes): graph version {old_meta['version']} reused, {len(old.nodes)} nodes, {len(old.edges)} edges")
        if model:
            sync(folder, model)
        return report_open(work, folder)
    g, notes = graph_build.build(a.target, a.ref or [], work, a.profile, model)
    renamed = {}
    if old:
        was = next((d for d, v in old_meta["docs"].items() if v["role"] == "target"), target)
        if was != target:
            renamed[was] = target
    old_copy = None
    no_text = [d for d, v in (old_meta.get("docs", {}) if old else {}).items() if not (previous / TEXT_DIR / f"{d}.txt").exists()
               and v["text_sha"] != docs.get(renamed.get(d, d), {}).get("text_sha")]
    if old and previous.resolve() == folder.resolve() and (folder / TEXT_DIR).exists():          # keep the old text before it is overwritten
        old_copy = work / "graph_previous"
        shutil.rmtree(old_copy, ignore_errors=True)
        shutil.copytree(folder / TEXT_DIR, old_copy / TEXT_DIR)
    copy_texts(folder, files)
    text = texts(folder, {"docs": docs})
    patterns, _ = id_index.load_patterns(None, work, a.profile)
    defined = {}
    for doc in docs:
        index = id_index.build_index([folder / TEXT_DIR / f"{doc}.txt"], patterns)
        defined[doc] = sorted({n["attrs"]["code"] for n in g.nodes.values() if n["src"]["doc"] == doc and n["attrs"].get("code") in index
                               and not n["attrs"].get("undefined")})
    info = {"version": 1, "docs": docs, "sections": section_hashes(folder, text, docs), "sections_read": {}, "gaps_justified": {},
            "defined_ids": defined, "notes": notes, "model": os.path.relpath(model.resolve(), folder.resolve()) if model else ""}
    if old:
        info["version"] = old_meta.get("version", 1) + 1
        info["sections_read"] = {re.sub(r"^sec:([^#]+)", lambda m: "sec:" + renamed.get(m.group(1), m.group(1)), k): v
                                 for k, v in old_meta.get("sections_read", {}).items()}
        info["gaps_justified"] = old_meta.get("gaps_justified", {})
        lost = carry_over(old, g, text, renamed)
        summary, touched = changed_nodes(old_copy or previous, old_meta["docs"], folder, docs, renamed, g, work, a.profile)
        if no_text:          # nothing to compare with: everything the model had added is to be checked again
            touched |= {n for n, x in g.nodes.items() if x["attrs"].get("origin") == "model"}
            summary.append(f"no earlier text of {', '.join(no_text)}: changed lines unknown, every model-added node is on the re-check list")
        recheck = around(g, sorted(touched), NEAR)
        info["recheck"] = sorted(n for n in recheck if g.nodes[n]["type"] != "section")
        info["lost"] = sorted(lost)
        lines = [f"# Graph update to version {info['version']}", *[f"- {s}" for s in summary],
                 "", "## Re-check (nodes in changed lines and their 2-neighbourhood)"]
        lines += [f"- {n} [{g.nodes[n]['type']}] {where(g.nodes[n]['src'])}{' (changed)' if n in touched else ''}" for n in info["recheck"]] or ["- none"]
        code = sorted({f"- {e['from']} -> {e['attrs'].get('code')} ({e['attrs'].get('rule')})" for e in list(g.edges.values()) + list(old.edges.values())
                       if e["type"] == "implemented-by" and (e["from"] in recheck or e["from"] in lost or e["from"] not in g.nodes)})
        lines += ["", "## Code places to check again (implemented-by)", *code] if code else []
        lines += ["", "## Model-added elements that could not be placed in the new text (dropped)"] + ([f"- {x}" for x in info["lost"]] or ["- none"])
        (folder / "update.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"documents differ: update to version {info['version']}; re-check list {len(info['recheck'])} node(s), dropped {len(lost)} -> {folder / 'update.md'}")
    if old_copy:
        shutil.rmtree(old_copy, ignore_errors=True)
    g.save(folder)
    write_json(folder / META_FILE, info)
    progress.checkpoint(work, "graph_blocks", [])
    kinds = {}
    for n in g.nodes.values():
        kinds[n["type"]] = kinds.get(n["type"], 0) + 1
    print(f"{folder / GRAPH_FILE}: {len(g.nodes)} nodes ({', '.join(f'{k} {v}' for k, v in sorted(kinds.items()))}), {len(g.edges)} edges")
    for n in notes:
        print("NOTE:", n)
    report_open(work, folder)


def report_open(work, folder):
    left = graph_checks.open_blocks(read_meta(folder))
    print(f"section blocks to read: {', '.join(map(str, left)) or 'none'}" + (" (graph.py blocks)" if left else ""))


# ---------- reading blocks ----------
def cmd_blocks(a):
    folder, g, info = run_graph(a.work)
    left = graph_checks.open_blocks(info)
    if not left:
        print("every section block is read"); return
    if a.block is None:
        for n, ids in left.items():
            print(f"block {n}: {len(ids)} section(s) to read")
        a.block = next(iter(left))
    node_types, edge_types, data = types(a.work)
    print(f"node types: {', '.join(sorted(node_types))}\nedge types: {', '.join(sorted(edge_types))}")
    secs = {s["id"]: s for s in info["sections"]}
    for sid in left.get(a.block, []):
        s = secs[sid]
        inside = [e["to"] for e in g.links("contains", source=sid) if g.nodes.get(e["to"], {}).get("type") != "section"]
        print(f"## {sid}  {s['doc']} {s['start']}..{s['end']}  «{g.nodes.get(sid, {}).get('label', '')[:60]}»"
              + (f"\n   nodes: {', '.join(inside[:25])}" + (f" … +{len(inside) - 25}" if len(inside) > 25 else "") if inside else ""))
    print(f"Read these sections, then: graph.py add part.json --block {a.block}")


def normalise(x, text):
    src = x.get("src") or {}
    loc = src.get("loc") or loc_of(src) if (src.get("loc") or src.get("lines")) else ""
    return {"doc": src.get("doc"), **{k: v for k, v in make_src(src.get("doc"), loc, "").items() if k != "doc"},
            "quote": " ".join(str(src.get("quote", "")).split())}


def cmd_add(a):
    folder, g, info = run_graph(a.work)
    text = texts(folder, info)
    node_types, edge_types, _ = types(a.work)
    part = json.loads(Path(a.part).read_text(encoding="utf-8"))
    bad, added = [], [0, 0]

    def source(x, name):
        src = normalise(x, text)
        if len(src["quote"].split()) > graph_checks.QUOTE_WORDS:
            bad.append(f"{name}: quote longer than {graph_checks.QUOTE_WORDS} words"); return None
        if not src["quote"] or not text.has(src):
            bad.append(f"{name}: no source (src needs doc, loc and a quote that stands at that place)"); return None
        return src

    for n in part.get("nodes", []):
        name = n.get("id", "(node without id)")
        src = source(n, name)
        if not n.get("id") or src is None:
            continue
        attrs = {**(n.get("attrs") or {}), "origin": "model"}
        have = g.nodes.get(n["id"])
        if have:
            if n.get("type") not in (None, have["type"]):
                bad.append(f"{name}: this id already is a {have['type']} node"); continue
            have["attrs"].update(attrs)
        elif n.get("type") not in node_types:
            bad.append(f"{name}: unknown node type {n.get('type')!r}"); continue
        else:
            g.nodes[n["id"]] = {"id": n["id"], "type": n["type"], "label": short(n.get("label") or n["id"], 20), "attrs": attrs, "src": src}
        added[0] += 1
    for e in part.get("edges", []):
        name = f"{e.get('from')} -{e.get('type')}-> {e.get('to')}"
        src = source(e, name)
        if src is None:
            continue
        if e.get("type") not in edge_types:
            bad.append(f"{name}: unknown edge type"); continue
        missing = [x for x in (e.get("from"), e.get("to")) if x not in g.nodes]
        if missing:
            bad.append(f"{name}: no such node {', '.join(map(str, missing))}"); continue
        attrs = {**(e.get("attrs") or {}), "origin": "model"}
        if e["type"] == "contradicts" and not str(attrs.get("finding", "")).strip():
            bad.append(f"{name}: contradicts is only for a verified contradiction, name it in attrs.finding (IF-n)"); continue
        edge = {"from": e["from"], "to": e["to"], "type": e["type"], "attrs": attrs, "src": src}
        g.edges[(e["from"], e["type"], e["to"], loc_of(src))] = edge
        added[1] += 1
    g.save(folder)
    if a.block is not None and not bad:
        ids = graph_checks.open_blocks(info).get(a.block, [])
        hashes = {s["id"]: s["hash"] for s in info["sections"]}
        info["sections_read"].update({i: hashes[i] for i in ids})
        write_json(folder / META_FILE, info)
        progress.checkpoint(a.work, "graph_blocks", [f"block {a.block}"])
    print(f"{added[0]} node(s), {added[1]} edge(s) recorded")
    if bad:
        print("REJECTED:\n  " + "\n  ".join(bad)); sys.exit(1)
    report_open(a.work, folder)


def cmd_check(a):
    folder, _, _ = run_graph(a.work)
    work = Path(a.work)
    x = graph_checks.examine(work, folder)
    unjustified = {k: v for k, v in x["gaps"].items() if k not in x["justified"]}
    info = x["meta"]
    info["coverage"] = {"nodes": len(x["graph"].nodes), "edges": len(x["graph"].edges), "gaps": len(x["gaps"]), "justified": len(x["justified"]),
                        "blocks_open": len(x["blocks"]), "errors": len(x["errors"])}
    write_json(folder / META_FILE, info)
    write_json(work / "graph_check.json", {"errors": x["errors"], "warnings": x["warnings"], "gaps": x["gaps"], "justified": x["justified"],
                                           "blocks_open": sorted(x["blocks"])})
    progress.checkpoint(work, "graph_blocks", [])
    for e in x["errors"]:
        print("ERROR  :", e)
    for w in x["warnings"]:
        print("WARNING:", w)
    for k, v in unjustified.items():
        print(f"GAP    : {k}: {v}")
    print(f"{info['coverage']['nodes']} nodes, {info['coverage']['edges']} edges; {len(x['errors'])} error(s), "
          f"{len(unjustified)} unjustified gap(s), blocks to read: {', '.join(map(str, x['blocks'])) or 'none'}")
    sys.exit(1 if x["errors"] or unjustified or x["blocks"] else 0)


def cmd_justify(a):
    folder, g, info = run_graph(a.work)
    gaps = graph_checks.coverage(g, texts(folder, info), info)
    bad, done = [], 0
    for k, why in json.loads(Path(a.part).read_text(encoding="utf-8")).items():
        if k not in gaps:
            bad.append(f"{k}: not a gap"); continue
        if not str(why).strip():
            bad.append(f"{k}: give a reason"); continue
        info.setdefault("gaps_justified", {})[k] = str(why).strip(); done += 1
    write_json(folder / META_FILE, info)
    print(f"{done} gap(s) justified; open: {sum(1 for k in gaps if k not in info.get('gaps_justified', {}))}")
    if bad:
        print("REJECTED:\n  " + "\n  ".join(bad)); sys.exit(1)


def sync(folder, model):
    g, info = Graph.load(folder), read_meta(folder)
    for nid in [n for n, x in g.nodes.items() if x["attrs"].get("model") and x["type"] in ("process", "step")]:
        del g.nodes[nid]
    for k in [k for k, e in g.edges.items() if e["attrs"].get("model")]:
        del g.edges[k]
    notes = []
    target = next(d for d, v in info["docs"].items() if v["role"] == "target")
    graph_build.model_nodes(g, model, target, texts(folder, info), notes)
    g.save(folder)
    info["model"] = os.path.relpath(Path(model).resolve(), folder.resolve())
    write_json(folder / META_FILE, info)
    print(f"process model synced: {len(g.of_type('step'))} step node(s)" + "".join(f"\nNOTE: {n}" for n in notes))


def cmd_sync(a):
    folder, _, _ = run_graph(a.work)
    model = model_path(folder, a.model)
    if not model:
        die("no process_model.yaml (give --model)")
    sync(folder, model)


# ---------- queries ----------
def node_line(n):
    attrs = "; ".join(f"{k}={v}" for k, v in n["attrs"].items() if k not in ("origin", "model", "defined_at", "level", "number", "code") and v not in (None, "", []))
    return f"N {n['id']} [{n['type']}] {n['label'][:90]}" + (f" {{{attrs[:200]}}}" if attrs else "") + f" @{where(n['src'])}"


def edge_line(e):
    attrs = "; ".join(f"{k}={v}" for k, v in e["attrs"].items() if k not in ("origin", "model"))
    return f"E {e['from']} -{e['type']}-> {e['to']}" + (f" {{{attrs[:120]}}}" if attrs else "") + f" @{where(e['src'])}"


def show(g, ids, edges=None):
    ids = [i for i in ids if i in g.nodes]
    keep = set(ids)
    edges = edges if edges is not None else [e for _, e in sorted(g.edges.items()) if e["from"] in keep and e["to"] in keep]
    return [node_line(g.nodes[i]) for i in ids] + [edge_line(e) for e in edges]


def path_between(g, a, b):
    near = {}
    for e in g.edges.values():
        near.setdefault(e["from"], []).append((e["to"], e))
        near.setdefault(e["to"], []).append((e["from"], e))
    came, todo = {a: None}, deque([a])
    while todo:
        x = todo.popleft()
        for y, e in sorted(near.get(x, []), key=lambda p: (p[0], p[1]["type"])):
            if y not in came:
                came[y] = (x, e); todo.append(y)
    if b not in came:
        return None
    ids, edges = [b], []
    while came[ids[-1]]:
        x, e = came[ids[-1]]
        ids.append(x); edges.append(e)
    return ids[::-1], edges[::-1]


def rule_subgraph(g, rule, text=None, info=None, seeds=SEEDS):
    """Ids of the nodes that match the rule's keywords and scope, plus one step of neighbours."""
    words, scope = graph_checks.keywords_of(rule), graph_checks.scope_of(rule)
    scored = []
    for nid, n in g.nodes.items():
        got = len(graph_checks.hits(words, graph_checks.haystack(n)))
        if got:
            scored.append((-got, -len(graph_checks.hits(scope, graph_checks.haystack(n))), n["type"] == "section", nid))
    if not scored and text:          # no node says it: the sections whose own lines do
        for s in info.get("sections", []):
            at, rows = text.index[s["doc"]], text.rows[s["doc"]]
            got = len(graph_checks.hits(words, " ".join(t for _, t in rows[at[s["start"]]:at[s["end"]] + 1])))
            if got and s["id"] in g.nodes:
                scored.append((-got, 0, True, s["id"]))
    scored.sort()
    best = -scored[0][0] if scored else 0
    first = [x[-1] for x in scored if -x[0] >= max(1, best - 1)][:seeds]
    return first, sorted(around(g, first, 1), key=lambda i: (g.nodes[i]["src"]["doc"], g.nodes[i]["src"].get("page") or 0, i))


def places(g, ids, text):
    """{doc: line numbers to read}: ±3 lines around each node's source; a table or table-row node brings its table's rows; a node of a
    page without a text line (graphics) brings that page."""
    def table_of(nid):          # "table:<doc>:<name>" and its "row:<doc>:<name>:<n>"; None for anything else
        kind, _, rest = nid.partition(":")
        return rest if kind == "table" and rest else rest.rsplit(":", 1)[0] if kind == "row" and rest else None

    out, tables = {}, {}
    for nid, n in g.nodes.items():
        if table_of(nid):
            tables.setdefault(table_of(nid), []).append(n)
    for i in ids:
        n = g.nodes[i]
        group = tables.get(table_of(i), [n])
        at = [(x["src"], text.position(x["src"])) for x in group]
        src = n["src"]
        rows = text.rows.get(src["doc"], [])
        want = out.setdefault(src["doc"], set())
        found = [k for _, k in at if k is not None]
        if not found:
            want |= {k for k, (loc, _) in enumerate(rows) if src.get("page") and loc.startswith(f"p{src['page']}:")}
        elif len(group) > 1:
            want |= set(range(min(found), max(found) + 1))
        else:
            want |= set(search.window(len(rows), found[0], READ_AROUND))
    return out


def read_lines(ids_places, text):
    """The text of the places, ready to be read."""
    out = []
    for doc, want in sorted(ids_places.items()):
        rows = text.rows.get(doc, [])
        for a, b in search.merged(want):
            out.append(f"--- {doc} {rows[a][0]}..{rows[b][0]}")
            out += [f"{loc}\t{t}" for loc, t in rows[a:b + 1]]
    return out


def listing(g, seeds, ids):
    """Compact: one line per matched node (type, place, short label), the neighbours as ids with their place only."""
    out = [f"{i} [{g.nodes[i]['type']}] {loc_of(g.nodes[i]['src'])} {g.nodes[i]['label'][:40]}" for i in seeds]
    rest = [f"{i}@{loc_of(g.nodes[i]['src'])}" for i in ids if i not in seeds and g.nodes[i]["type"] != "section"]
    return out + (["near: " + " ".join(rest)] if rest else [])


def rules_of(a):
    from matrix import load_rules
    return load_rules(a.rules or Path(a.work) / "rules.json")


def cmd_query(a):
    folder, g, info = run_graph(a.work)
    if a.what == "find":
        want = dict(x.split("=", 1) for x in a.attr or [])
        found = [n["id"] for _, n in sorted(g.nodes.items()) if (not a.type or n["type"] == a.type)
                 and all(str(v).lower() in str(n["attrs"].get(k, "")).lower() for k, v in want.items())]
        print("\n".join(show(g, found, [])) or "(no node)")
        return
    if a.what in ("neighbors", "path"):
        need = 1 if a.what == "neighbors" else 2
        if len(a.ids) != need or any(i not in g.nodes for i in a.ids):
            die(f"{a.what} needs {need} existing node id(s); missing: {[i for i in a.ids if i not in g.nodes]}")
    if a.what == "neighbors":
        near = {a.ids[0]}
        edges = []
        for _ in range(a.depth):
            step = [e for e in g.edges.values() if (e["from"] in near or e["to"] in near) and e not in edges]
            edges += step
            near |= {e["from"] for e in step} | {e["to"] for e in step}
        print("\n".join(show(g, sorted(near), sorted(edges, key=lambda e: (e["from"], e["type"], e["to"])))))
        return
    if a.what == "path":
        found = path_between(g, *a.ids)
        print("\n".join(show(g, *found)) if found else "(no path)")
        return
    if not a.rule:
        die("subgraph needs --rule R-…")
    rule = next((r for r in rules_of(a) if r["id"] == a.rule), None)
    if rule is None:
        die(f"no rule {a.rule}")
    text = texts(folder, info)
    seeds, ids = rule_subgraph(g, rule, text, info)
    print(f"# {rule['id']} keywords: {', '.join(graph_checks.keywords_of(rule))}")
    if not ids:
        print("nothing matched: search the whole text (search.py)")
        return
    for line in listing(g, seeds, ids):
        print(line)
    for line in read_lines(places(g, ids, text), text):
        print(line)


def measurement(work, rules, seeds=SEEDS):
    folder, g, info = run_graph(work)
    text = texts(folder, info)
    size = {d: [len(f"{loc}\t{t}\n") for loc, t in rows] for d, rows in text.rows.items()}
    whole = sum(sum(v) for v in size.values())
    docs = [(d, rows) for d, rows in text.rows.items()]
    out = []
    for r in rules:
        first, ids = rule_subgraph(g, r, text, info, seeds)
        listed = sum(len(x) + 1 for x in listing(g, first, ids))
        want_lines = places(g, ids, text)
        read = sum(len(x) + 1 for x in read_lines(want_lines, text))
        found = len("\n".join(search.rule_block(docs, [r], 8)))
        out.append({"rule": r["id"], "graph": listed, "text": read, "with": listed + read if ids else whole, "search": found, "full": whole,
                    "nothing": not ids, "read": want_lines})
    return out


def summary_of(rows):
    """{column: (average, worst)} of the characters read per rule."""
    return {k: (sum(r[k] for r in rows) // len(rows), max(r[k] for r in rows)) for k in ("with", "search", "full")}


def cmd_measure(a):
    rows = measurement(a.work, rules_of(a))
    if not rows:
        die("no rules")
    print("| Rule | listing | windows | graph total | search.py block | full text |")
    print("|---|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['rule']} | {r['graph']} | {r['text']} | {r['with']}{' (nothing matched: full text)' if r['nothing'] else ''} | {r['search']} | {r['full']} |")
    s = summary_of(rows)
    print("characters per rule, average / worst: " + "; ".join(f"{n} {s[k][0]} / {s[k][1]}" for k, n in (("with", "graph"), ("search", "search.py"), ("full", "full text"))))


def main():
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)

    def command(name, fn):
        p = sp.add_parser(name); p.add_argument("--work", default="work"); p.set_defaults(f=fn)
        return p

    p = command("build", cmd_build); p.add_argument("--target", required=True); p.add_argument("--ref", nargs="*"); p.add_argument("--dir")
    p.add_argument("--model"); p.add_argument("--from", dest="source"); p.add_argument("--profile", action="append")
    p = command("blocks", cmd_blocks); p.add_argument("--block", type=int)
    p = command("add", cmd_add); p.add_argument("part"); p.add_argument("--block", type=int)
    command("check", cmd_check)
    p = command("justify", cmd_justify); p.add_argument("part")
    p = command("sync", cmd_sync); p.add_argument("--model")
    p = command("query", cmd_query); p.add_argument("what", choices=("neighbors", "find", "path", "subgraph")); p.add_argument("ids", nargs="*")
    p.add_argument("--depth", type=int, default=1); p.add_argument("--type"); p.add_argument("--attr", action="append"); p.add_argument("--rule"); p.add_argument("--rules")
    p = command("measure", cmd_measure); p.add_argument("--rules")
    a = ap.parse_args(); a.f(a)


if __name__ == "__main__":
    import output
    output.run(main)
