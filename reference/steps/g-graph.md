# G. Document graph

The target and the references become a graph once. It feeds the **deterministic checks** and the **update impact**; it is NOT the reading path (measured on two short fixtures: its worst case read more than `search.py` on both). **It is an index, not evidence:** cite the text (`verify` rejects evidence that names only the graph). Format and core types: `scripts/graph_store.py`; a profile adds node types.

## When
1. **Build** right after step 0 (extraction, profile). For PDF tables extract with `--tables`.
```bash
python3 $S/graph.py build --target work/ex/target.txt --ref work/ex/ref.txt [--from .rule-check/<earlier doc>]
```
The deterministic part: sections, IDs and their references, number+unit parameters, enumerated lists, actors, table rows, figure pages, the process model. It is written to `.rule-check/<document>/`. Report its `NOTE:` lines (what could not be read).

2. **Read every section block (20 sections) before step 3** (depth `quick`: skip this) and add what no script sees:
```bash
python3 $S/graph.py blocks                      # next block, node and edge types, nodes already there
python3 $S/graph.py add work/graph_part_01.json --block 1
```
```json
{"nodes":[{"id":"ex:name","type":"example-entity","label":"Name","attrs":{},"src":{"doc":"target","loc":"p4:L2","quote":"≤15 words standing there"}}],
 "edges":[{"from":"figure:target:p4","to":"ex:name","type":"shows","attrs":{"status":"approved","date":"2026-01-02"},"src":{…}}]}
```
What to add: `performs` (actor → what it does), `uses-param`, `produces`/`consumes`, `shows` (screen/figure/table → example data, its properties on the EDGE), `same-as`, target `list` nodes (`attrs.items`) with `traces-to` the reference list, `traces-to` for every statement resting on a reference (nothing there: point it at a node with `attrs.undefined: true`), a name for an unnamed parameter (`attrs.name`). No source → not in the graph; interpretation → `attrs.assumption: true`; `contradicts` only for a verified contradiction (`attrs.finding: "IF-n"`). A block with nothing to add: empty lists.

3. **Check**, then justify each gap that needs no node (one line each):
```bash
python3 $S/graph.py check                       # no source, dangling edge, unknown type, one ID twice, pages/IDs/headings without a node
python3 $S/graph.py justify work/gaps.json      # {"page:target:2": "cover page"}
```
Mandatory step `graph`; run `check` again after any change.

## Use
`checks.py scan` and `param_check.py scan` read the graph by themselves: their `why` shows example data that disagrees, group members without a `performs` edge, list members missing, statements tracing to nothing. To follow a relation:
```bash
python3 $S/graph.py query subgraph --rule R-007     # matched nodes and their lines ±3
python3 $S/graph.py query neighbors <id> --depth 2 | find --type screen --attr visual=screen | path <a> <b>
```
Nothing matched is no proof of absence: search the text.

## Later runs
Process model: after building or changing it, `graph.py sync` (`check` fails when graph and YAML disagree). Unchanged documents: the graph is reused. Changed: it is updated and `update.md` lists what to check again; **a new version under another file name needs `--from .rule-check/<old>`**. Always hand the user `graph.jsonl`, `graph_meta.json` and the `text/` folder at the end; in a new chat pass the uploaded folder to `--from` (without `text/` the changed lines cannot be told). `--fresh` moves graphs aside.
