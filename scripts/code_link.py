#!/usr/bin/env python3
"""implemented-by edges of the document graph: requirement -> code symbol (standard library only). The edge's source is the requirement's
place in the DOCUMENT; the code place and quote are attributes, so the document text stays code-free."""
import re, sys
from pathlib import Path
import code_check, code_trace, graph_store


def link(work, folder):
    folder = Path(folder)
    if not (folder / graph_store.GRAPH_FILE).exists():
        sys.exit(f"no graph in {folder}: build it from the document first (graph.py build)")
    g = graph_store.Graph.load(folder)
    text = graph_store.texts(folder)
    code = code_trace.Code(code_check.need(work, "code_index.json", "code_index.py"))
    rules = {r["id"]: r for r in code_check.need(work, "code_scope.json", "code_check.py scope")["rules"]}
    for key in [k for k, e in g.edges.items() if e["type"] == "implemented-by" and e["attrs"].get("rule") in rules]:
        del g.edges[key]          # relinking replaces the earlier code places of these rules
    made, lost = 0, []
    for rid, v in code_check.read(work, "code_results.json", {}).items():
        if rid not in rules or not v.get("evidence"):
            continue
        ids = code_trace.doc_ids(rules[rid])
        node = next((n for n in sorted(g.nodes) if any(n == i or n.endswith(":" + i) for i in ids)), None)
        if node is None:          # no node for it: one for the rule, at the place the document says it
            quote = graph_store.short(code_trace.quote_of(rules[rid]))
            at = next(((doc, loc) for doc in text.rows if (loc := text.find(doc, quote))), None)
            if at is None:
                lost.append(rid); continue
            node = g.node(f"rule:{rid}", "rule", quote, graph_store.make_src(at[0], at[1], quote), origin="model")
        for e in v["evidence"]:
            path, line = code_check.place(e["at"])
            symbols = [s for f in code.files if f["path"] == path for s in f["symbols"] if s["from"] <= line <= s["end"]]
            named = [c for f in code.files if f["path"] == path for c in f["constants"] + f["enums"] if c["line"] == line]
            name = min(symbols, key=lambda s: s["end"] - s["from"])["name"] if symbols else named[0]["name"] if named else str(line)
            src = g.nodes[node]["src"]
            target = g.node(f"code:{path}:{name}", "code-symbol", f"{path} {name}", dict(src), origin="model")
            g.edge(node, "implemented-by", target, dict(src), origin="model", rule=rid, code=e["at"], code_quote=graph_store.short(e["quote"]), verdict=v["result"])
            made += 1
    g.save(folder)
    print(f"{made} implemented-by edge(s) written to {folder}" + (f"; not found in the document, not linked: {', '.join(lost)}" if lost else ""))
