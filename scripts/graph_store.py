#!/usr/bin/env python3
"""The document graph on disk (standard library only): <dir>/graph.jsonl (one node or edge per line), <dir>/graph_meta.json and
<dir>/text/ (the extracted text the graph was built from). work/graph_ref.json names the graph of the current run.

  node  {"id", "type", "label", "attrs": {}, "src": {"doc", "page", "lines", "quote"}}
  edge  {"from", "to", "type", "attrs": {}, "src": {…}}
Every node and edge has a src; "page" is null for documents without pages (DOCX, text). The core types are below; a profile adds its own
in the "graph" block of its data.
"""
import hashlib, json, re
from pathlib import Path
from id_index import parse_lines, doc_stem
import profiles

CORE_NODES = ("section", "requirement", "rule", "actor", "role", "term", "parameter", "list", "figure", "table", "table-row",
              "example-entity", "date", "document", "artifact", "external-system", "open-issue", "process", "step", "code-symbol")
CORE_EDGES = ("contains", "refers-to", "defines", "performs", "uses-param", "produces", "consumes", "traces-to", "shows", "same-as",
              "precedes", "contradicts", "implemented-by")
GRAPH_FILE, META_FILE, TEXT_DIR, POINTER = "graph.jsonl", "graph_meta.json", "text", "graph_ref.json"
QUOTE_WORDS = 15


def fold(s):
    return str(s).replace("İ", "i").lower()


def flat(s):
    return "".join(re.findall(r"\w+", fold(s)))


def slug(s):
    return "-".join(re.findall(r"\w+", fold(s)))[:50] or "x"


def short(s, words=QUOTE_WORDS):
    return " ".join(str(s).split()[:words])


def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else str(data).encode("utf-8")).hexdigest()


def types(work=None, profile=None):
    """(node types, edge types, graph data of the selected profiles)."""
    data = profiles.active(work, profile)["graph"]
    return set(CORE_NODES) | set(data["node_types"]), set(CORE_EDGES) | set(data["edge_types"]), data


# ---------- sources ----------
def make_src(doc, loc, text=""):
    m = re.match(r"p(\d+):(.+)$", str(loc))
    return {"doc": doc, "page": int(m.group(1)) if m else None, "lines": m.group(2) if m else str(loc), "quote": short(text)}


def loc_of(src):
    first = str(src.get("lines", "")).split("-")[0]
    return f"p{src['page']}:{first}" if src.get("page") else first


def where(src):
    page = f"p{src['page']}:" if src.get("page") else ""
    return f"{src.get('doc', '?')} {page}{src.get('lines', '')}".rstrip()


class Text:
    """The extracted lines of the graphed documents, by document name."""

    def __init__(self, files):
        self.rows = {doc_stem(f): list(parse_lines(f)) for f in files}
        self.index = {d: {loc: i for i, (loc, _) in enumerate(rows)} for d, rows in self.rows.items()}

    def position(self, src):
        return self.index.get(src.get("doc"), {}).get(loc_of(src))

    def line(self, doc, loc):
        i = self.index.get(doc, {}).get(loc)
        return self.rows[doc][i][1] if i is not None else ""

    def has(self, src, window=6):
        """Is the quote really at the cited place? A page without a line (graphics) only needs the page to exist."""
        doc = src.get("doc")
        if doc not in self.rows:
            return False
        i = self.position(src)
        if i is None:
            return str(src.get("lines")) == "-" and any(loc.startswith(f"p{src.get('page')}:") for loc, _ in self.rows[doc]) or \
                str(src.get("lines")) == "-" and bool(src.get("page"))
        quote = flat(src.get("quote", ""))
        return bool(quote) and quote in flat(" ".join(t for _, t in self.rows[doc][i:i + window]))

    def find(self, doc, quote, near=0):
        """The location nearest to line number `near` where the quote starts, or None."""
        want = flat(quote)
        rows = self.rows.get(doc, [])
        if not want:
            return None
        hits = []
        for i, (loc, text) in enumerate(rows):
            joined = flat(" ".join(t for _, t in rows[i:i + 6]))
            start = joined.find(want)
            if 0 <= start < max(1, len(flat(text))):
                hits.append((abs(i - near), i, loc))
        return min(hits)[2] if hits else None


# ---------- the graph ----------
def edge_key(e):
    return (e["from"], e["type"], e["to"], loc_of(e.get("src") or {}))


class Graph:
    def __init__(self):
        self.nodes, self.edges, self.duplicates, self.bad = {}, {}, [], []

    @classmethod
    def load(cls, folder):
        g = cls()
        path = Path(folder) / GRAPH_FILE
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines() if path.exists() else [], 1):
            if not line.strip():
                continue
            try:
                x = json.loads(line)
                for k, v in (("attrs", {}), ("type", "?"), ("label", ""), ("src", {"doc": None, "page": None, "lines": "-", "quote": ""})):
                    x[k] = x.get(k) or v          # a missing source is reported by the check, not a crash
                if "from" in x:
                    g.edges[edge_key(x)] = x
                elif x["id"] in g.nodes:
                    g.duplicates.append(x["id"])
                else:
                    g.nodes[x["id"]] = x
            except (ValueError, KeyError, TypeError) as e:
                g.bad.append(f"line {n}: {type(e).__name__}")
        return g

    def save(self, folder):
        folder = Path(folder); folder.mkdir(parents=True, exist_ok=True)
        rows = [self.nodes[k] for k in sorted(self.nodes)] + [self.edges[k] for k in sorted(self.edges)]
        (folder / GRAPH_FILE).write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows), encoding="utf-8")

    def node(self, nid, kind, label, src, **attrs):
        """Adds a node; an existing one keeps its type and source and only gains missing attributes."""
        if nid in self.nodes:
            have = self.nodes[nid]["attrs"]
            for k, v in attrs.items():
                have.setdefault(k, v)
        else:
            self.nodes[nid] = {"id": nid, "type": kind, "label": short(label, 20), "attrs": attrs, "src": src}
        return nid

    def edge(self, a, kind, b, src, **attrs):
        e = {"from": a, "to": b, "type": kind, "attrs": attrs, "src": src}
        self.edges.setdefault(edge_key(e), e)

    def of_type(self, *kinds):
        return [n for _, n in sorted(self.nodes.items()) if n["type"] in kinds]

    def links(self, kind=None, source=None, target=None):
        return [e for _, e in sorted(self.edges.items())
                if (kind is None or e["type"] == kind) and (source is None or e["from"] == source) and (target is None or e["to"] == target)]


# ---------- meta and the pointer of the run ----------
def read_json(path, default=None):
    p = Path(path)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def write_json(path, data):
    p = Path(path); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def folder_of(work):
    """The graph folder of this run (work/graph_ref.json), or None."""
    ref = read_json(Path(work) / POINTER) if work is not None else None
    return (Path(work) / ref["dir"]).resolve() if ref else None


def meta(folder):
    return read_json(Path(folder) / META_FILE, {})


def texts(folder, info=None):
    info = info or meta(folder)
    return Text([str(Path(folder) / TEXT_DIR / f"{doc}.txt") for doc in info.get("docs", {})
                 if (Path(folder) / TEXT_DIR / f"{doc}.txt").exists()])


def load_run(work):
    """(graph, meta) of this run, or (None, None)."""
    folder = folder_of(work)
    if folder is None or not (folder / GRAPH_FILE).exists():
        return None, None
    return Graph.load(folder), meta(folder)
