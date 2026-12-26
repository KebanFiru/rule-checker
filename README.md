# rule-check

A [Claude](https://claude.com) skill that checks one or more **target documents** (PDF/DOCX) against the rules in **reference documents**, exhaustively and in a single pass.

- **General checks + document-type profiles** on top of your own rules.
- A **document graph**: a compact, queryable index of what the documents say, used by the deterministic checks and to tell what an update affects.
- A **code-conformance mode**: a static check of whether a code base meets the rules, and what it does that no rule asks for.
- **Depth levels and a cost summary** for long documents.
- A **process model** of a document, used as a regression check when the document is updated.
- **Review comments** judged one by one.
- **No silent skipping:** whatever was not done is in the report with a reason, and `matrix.py verify` fails otherwise.

## Why

Asked to "check this document against that rules PDF", a model tends to find a few obvious problems and then finds new ones in every following round. `rule-check` removes that failure mode with three mechanisms:

1. **Rule register** – every checkable statement of the references becomes a numbered, atomic rule (`R-001…`) with source document, page and quote.
2. **Traceability + one result per rule** – each rule is checked on its own and gets exactly one result with evidence: ✅ compliant · ❌ violation · ⚠️ partial · ➖ not applicable · ❓ cannot verify · ⚖️ reference contradiction / team decision.
3. **Coverage verification** – `matrix.py verify` fails unless the report's coverage table has exactly one filled row per rule. The job is not finished until it passes.

**Nothing is skipped silently.** The report starts with a coverage summary, and `verify` fails if

- the document graph was not built, a section block was not read, or a page, ID or heading has no node and no reason,
- a page with a screenshot, diagram or table was neither looked at nor skipped with a stated reason,
- a section of a reference was not classified (rules, facts to check, open question, or descriptive with a reason),
- a conflicting duration or amount was left without a verdict,
- a document you named was replaced by a section of the target without saying so,
- a "section X is missing" finding hides the single missing items, or an absent open question is marked "not applicable",
- evidence points to a rule or decision that does not exist, a ❌ needs no change, or a contradiction inside the target is not written on the rules it concerns,
- a general or profile check was neither run and judged nor skipped with a reason,
- one of the mandatory steps (document graph, document type, document identity, reference coverage, visual inventory, parameter check, own-rule scan, internal findings, self-audit) was not run and no reason for skipping it was recorded, or a skip was recorded although other results need that step,
- the final self-audit (every finding, including those of the general and profile checks, and a random 10% of the compliant rows and of the dismissed check candidates, re-read against the source; the seed is printed in the report) is unfinished.

The rules your target declares about itself (e.g. `RULE-1` consistency rules) are checked against the whole document in a separate section, so they never inflate the reference coverage.

If your documents already number things `R7`, `F-2`, `TBD-1` or `IF-3`, the skill switches its own IDs to `RC-R-`, `RC-F-` … so they cannot be confused.

On top of that, deterministic scripts do what a model should not do by eye (text extraction with page/line numbers, cross-reference and ID checks, number/unit consistency, document diffs), and the model looks at page images for what text extraction cannot see (screenshots, figures).

## How it works

```mermaid
flowchart LR
  A[extract text<br/>and profile] --> B[document graph] --> C[reference coverage<br/>and rule register]
  C --> D[indexes and<br/>deterministic checks] --> E[one verdict per rule<br/>+ general and profile checks]
  E --> F[internal consistency,<br/>page images, reviews] --> G[self-audit] --> H[report + verify]
```

The workflow is four commands of `rc.py`. Only `candidates` prints text to judge, and each unit (document block, rule block, check candidates, page images, self-audit) only once; the model judges several units and records them in one part, so a whole run takes about ten `record` calls (`record … && candidates` in one call). The individual scripts stay available for when something goes wrong.

| Command (`SKILL.md`) | What happens | Scripts it runs |
|---|---|---|
| `rc.py prep` | environment, text with page/line numbers, document type, ID prefixes, named documents, section inventory, graph skeleton, ID/reference/parameter checks, visual inventory, document blocks; prints a short summary | `env_check.py`, `extract.py`, `doc_profile.py`, `prefixes.py`, `section_inventory.py`, `graph.py`, `id_index.py`, `xref_check.py`, `self_rules.py`, `param_check.py`, `visual_inventory.py`, `docx_to_pdf.py` |
| `rc.py candidates` | the next unit not shown yet: document blocks (compact view), then rule blocks with their evidence lines, check candidates, internal findings, page images, self-audit; `--again` shows what is shown and not recorded again (after a lost context) | `compact.py`, `plan_reads.py`, `checks.py`, `closers.py`, `search.py` |
| `rc.py record` | records one JSON part (it may cover several shown units), runs the gates for it; prints counts, open work and rejections only (at most 15 lines) | `matrix.py`, `checks.py`, `graph.py` |
| `rc.py finish` | coverage, report, `verify`, deliverables in `work/deliver/` and `work/deliver.zip` | `matrix.py`, `graph.py` |
| `rc.py read` | extracted text through the counter | |

Mandatory steps (`verify` fails if one is neither done nor skipped with a reason): the general and profile checks, `graph`, `profile`, `identity`, `reference`, `visual`, `params`, `self-rules`, `internal`, `self-audit`.

### Which file holds what

| File | Content |
|---|---|
| `work/progress.json` | what is done, skipped (with reason) and recorded, to resume a long run |
| `work/profile.json` | the document type(s) and why |
| `work/rules.json` | the rule register: rules and facts with source and quote |
| `work/results.json` | one verdict with evidence per rule |
| `work/checks/` | candidates and verdicts of the general and profile checks |
| `work/graph_ref.json`, `work/graph_check.json` | which graph this run uses; its last check |
| `.rule-check/<document>/graph.jsonl` | the document graph, one node or edge per line, each with its source place |
| `.rule-check/<document>/graph_meta.json`, `text/` | graph version, document hashes, coverage, sections read; the graphed text |
| `.rule-check/<document>/process_model.yaml`, `invariants.yaml`, `changelog.md` | process model, facts that must not break, version history |
| `work/report.md` | the report |

## Document graph

Nodes are sections, requirements, actors, terms, parameters, lists, figures, tables, example data and so on; edges say what contains, refers to, performs, uses, shows or traces to what. Every node and edge carries the page/line and a short quote; nothing without a source enters. The scripts build the skeleton, the model adds the meaning edges, `graph.py check` rejects unsourced or dangling elements and lists pages, IDs and headings nothing is connected to.

It makes five checks query-driven: the same example entity shown with different properties, group members without an action of their own, members a list lacks, statements that trace to nothing in the reference, one parameter with several values. **The graph is an index; verdicts rest on the text.** See [`reference/steps/g-graph.md`](reference/steps/g-graph.md).

## General checks and profiles

Every document: `groups` (rules about a group, per member) · `lists` (sets the reference enumerates) · `values` (numbers without a source) · `reverse` (what is attributed to the reference) · `terms` · `vague` · `outcomes` (outputs no step produces) · `examples` (inconsistent example data).

A candidate the text itself decides is closed by script (`closers.py`, verdict `ok-auto`, with the evidence that closed it) and not shown to the model: e.g. a cited section, ID and value that all exist in the reference, an abbreviation the reference defines, a sub-rule already in the register, a sentence that is itself the step producing an outcome. Every rule errs towards leaving the candidate to the model; closures are recomputed on every evaluation, listed in the report and sampled by the self-audit. Rules about a group with the same wording are shown once as `group:<wording>` and take one verdict.

| Profile (`reference/profiles/`) | Extra checks | Extra graph node types |
|---|---|---|
| `generic` (default) | none | none |
| `requirements-spec` | `quality-requirements`, `automation-quality`, `multiplicity`, `traceability` | use-case, screen, quality-req, data-entity |
| `contract-policy` | `defined-terms`, `obligations`, `terms-and-amounts`, `clause-references` | party, obligation, clause |
| `academic-paper` | `float-references`, `bibliography`, `abbreviations`, `venue-format` | citation, reference, equation |
| `cv-resume` | `dates`, `contact`, `style`, `page-limit`, `tech-names` | position, skill, date-range |
| `report-assignment` | `required-sections`, `submission-format`, `citations` | none |

The type is detected from the target (`generic` when unsure); what you say wins, and profiles combine. **A new profile is one file**, `reference/profiles/<name>.md`: a short description plus a `json` block with `title`, `detect` (headings, ID patterns, keywords), `checks` (each with a scanner), and optionally `patterns`, `units`, `concepts`, `groups`, `member_headings`, `visual` and `graph` (`node_types`, `edge_types`, `id_types`, `actor_types`, `actor_headings`).

## Use

Ask in natural language:

| Case | Example |
|---|---|
| Requirements specification + requirements report | "Use rule-check: `spec.pdf` is the target, `requirements_report.pdf` is the reference. Check every rule." |
| CV + job posting | "Check `cv.pdf` against `job_posting.pdf`." |
| Contract + policy | "Check `contract.docx` against our `supplier_policy.pdf`; the policy must not be changed." |
| Paper + journal rules | "Does `paper.pdf` follow `author_guidelines.pdf`?" |
| Update check | "`spec_v4.pdf` replaces `spec_v3.pdf`. What was expected, what regressed, what was not propagated?" |
| Review comments | "`review_a.docx` and `review_b.docx` comment on `spec.pdf`: which comments are valid?" |

The report is written in your language; quotes stay in their original language. It contains a coverage summary, a violations table, a coverage table with one row per rule, internal and visual findings, an *Environment* section and, with reviews, a per-person evaluation.

## Check code against a document (mode `code-conformance`)

"Does this repository do what `requirements.pdf` says?" The target is a folder or zip with code; the reference is a document or a rule register (`rules.json`) from an earlier run, which is reused instead of being extracted again.

```bash
python3 scripts/progress.py start work/progress.json --mode code-conformance
python3 scripts/code_index.py path/to/code.zip
python3 scripts/code_check.py scope --rules work/rules.json --report old_report.md --person NAME
python3 scripts/code_check.py trace
python3 scripts/code_check.py record work/code_part.json
python3 scripts/code_check.py reverse
python3 scripts/code_check.py report -o work/code_report.md
python3 scripts/code_check.py verify work/code_report.md
python3 scripts/code_check.py link --graph .rule-check/requirements
```

- **Scope:** all rules, or chosen rule IDs (`--only`), reference sections (`--sections`), document IDs (`--ids`), or one person's part of an earlier report (`--report` with `--person`). Rules marked manual in the register, or ➖ in the earlier report, are left out and listed.
- **Verdicts:** ✅ met, ⚠️ partly, ❌ missing, ⛔ contradicts, ➖ nothing to do with code, ❓ not verifiable statically. Evidence is file:line with a quote that `verify` looks up in the file.
- **Differences found by script, each judged by the model:** parameter values against constants, who may do something against authorisation checks, an enumerated set against enumerations, a refusal where the rule allows an exception. A ✅ rule that no test names is reported as untested.
- **The other direction:** routes, UI texts and rule-bearing functions that no verdict reaches. Whether that is an extra feature or a missing requirement is your decision.
- Mandatory steps: `code-index`, `code-trace`, `code-reverse`. Every rule in scope needs a verdict; a skip cannot replace it.

**What it cannot tell.** The check is static: nothing is run, built or installed. Runtime behaviour, external services, database contents, deployment settings and anything wired by reflection or configuration is not verified. Only Python is parsed; JavaScript/TypeScript, Java, C#, Go and C/C++ are read with regular expressions and can miss symbols. The differences are heuristics: they can miss a problem and can point at nothing.

## Depth and cost

`progress.py start work/progress.json --depth quick|standard|full` (default `full`, fixed for the run).

| Depth | Judged | Left out (counted at the top of the report) |
|---|---|---|
| `quick` | deterministic checks, check candidates, rules a deterministic signal points at, rules of high importance | other rules, the visual pass, reading the graph blocks |
| `standard` | every rule | page images of pages without an image or drawing |
| `full` | everything | nothing |

- **Requests, not output length:** a request costs about as much as the context it carries, so `rc.py` batches: document blocks up to about 22 000 characters of the compact view (`compact.py`, against the plain line view shown before: 9 % fewer characters on a laid-out specification with header, footer and table of contents, 4 % on dense prose, 60 % where boilerplate repeats on every page), rule blocks of up to 50 (fewer when their evidence would not fit one output; `--size`) whose reading plan is printed compactly too (`L8| …` under `== p3`, rule IDs as runs `R-001–R-011`, empty parts left out: 15 % fewer characters in the rule blocks of the long fixture, `plan_reads.py` files keep the full form), all page images in one message (up to 20 pages per Read, other pages left out through `visual_sheet.pdf`), one self-audit block. Units that fit go into one output (several small document blocks; the last rule block with the checks and what follows).
- **Short parts:** output tokens are the expensive ones. A rule that is a whole line is registered by its location (`source.loc`), `@p3:L4` in evidence is filled with the words of that line, several ➖ rules or check items share one entry.
- **Register reuse:** after a verified report the rules, section classes and reference graph rows are kept in `.rule-check/_register/`, keyed by the extracted reference text. The next run on the same reference (any target) takes them over and does not show the reference again; `prep` and the report say so. `--fresh` reads it anew. Not used when part of the reference is inside the target.
- **Reading:** `plan_reads.py plan` groups the rules by the region they look at; a full page is read only through `plan_reads.py full-page`, with a recorded reason. Pages with a full text layer and nothing to look at are text-only and never opened as images.
- **Quiet scripts** (run one by one): at most 10 lines; the whole output is in `work/logs/` (`--verbose` prints it).
- **Cache:** the same document (and options, and script version) is not extracted or indexed again; an unchanged graph and code index are reused. `--fresh` moves earlier work aside and must be used for a blind test.
- **Cost summary:** every report ends with the tool calls and characters (script calls measured; file and image reads recorded), an estimate of the model requests and the instruction bytes. `progress.json` keeps the same counters under `tools`. Before/after figures are in [`tests/README.md`](tests/README.md).

## Persistence

- **Claude Code:** automatic. `.rule-check/<document>/` stays next to your documents. Same document hash: the graph is reused. Changed: it is updated and lists what to re-check. A new version under a new file name is given the old folder (`graph.py build --from`).
- **Claude apps:** files do not survive the chat. Download what the run hands you (`graph.jsonl`, `graph_meta.json`, `text/`, `rules.json`, the process model) and upload it in the next chat, or add it to a Project.
- "From scratch" moves earlier work files and graphs aside unread.

## Install

The repository root is the skill root.

- **Claude apps:** download `rule-check.zip` from a [release](../../releases) (or build it with `make package`), then **Customize > Skills > Upload a skill**.
- **Claude Code:**
  ```bash
  git clone https://github.com/KebanFiru/rule-checker ~/.claude/skills/rule-check
  # or per project: <project>/.claude/skills/rule-check
  ```

Docker is optional: it is only the development environment.

## Requirements and environment

`python3` is enough to run the scripts. The rest is optional; nothing is installed by the skill, and `env_check.py` reports what is missing.

| Piece | Enables | Without it |
|---|---|---|
| poppler (`pdftotext`) and/or pypdf | PDF text; with both, a cross-check | no PDF text from scripts; with one, no cross-check |
| pypdf | which pages hold images and drawings | image detection skipped: read every page |
| pdfplumber | cell-level tables, tracked changes drawn in PDFs | table rows come from the text layout (noted in the graph); struck text reads as current |
| PyYAML | process model, invariants, impact analysis | those are unavailable; the model is not imported into the graph |
| LibreOffice (`soffice`), optional | DOCX → PDF for the visual pass | visual pass skipped with that reason |

## Scripts

All run as `python3 scripts/<name>.py …`; the workflow is in `SKILL.md`. `rc.py <command> --help` and `checks.py --help` hold the part formats and the definitions of the results and check verdicts.

| Script | Purpose |
|---|---|
| `rc.py` | the workflow: `prep`, `candidates`, `record`, `finish`, `read` |
| `instructions.py` | how many bytes of instruction text each mode and profile loads (limit 20 KB, asserted by `make package` and the tests) |
| `env_check.py` | versions of the optional libraries/tools; lists the checks that cannot run here |
| `extract.py` | PDF (pdftotext and/or pypdf) / DOCX (zip + XML) / TXT → text with page/line numbers; DOCX comments and tracked changes with authors; second-opinion cross-check, normalization and repair of extraction artifacts; `--tables`, `--engine`, `--reading-order` |
| `compact.py` | the compact view the model reads (rule-check's own PDF-to-text condensing, standard library only): running headers/footers named once in full with their pages instead of repeated per page (a header that differs stays visible), wrapped lines joined into items labelled `L9-14` (at most 6 lines, never across a page, table row, list item or section), dot leaders shrunk, verbatim repeats within one target block shown as `(= p2:L4-6)`; locations and the extracted `.txt` are unchanged, so every citation still lands on real lines. `compact.py FILE.txt\|FILE.pdf [-o OUT] [--stats]` |
| `docx_to_pdf.py` | DOCX → PDF with headless LibreOffice (60 s limit, never fails the run) for the visual pass |
| `id_index.py`, `xref_check.py` | ID definitions vs references; undefined, duplicate and skipped IDs; same ID with different titles; number+unit inventory |
| `matrix.py`, `gates.py` | rule × target candidate matrix, checkpoints in blocks of 20, coverage summary and table, `verify` |
| `visual_inventory.py` | which pages need the visual pass (images, drawings, captions), Read batches, per-page log |
| `section_inventory.py` | reference section structure and classification; matches the documents the user named to files |
| `param_check.py`, `param_concepts.json` | number+unit values (English and Turkish) per concept; conflicts with the references and the process model |
| `search.py` | many terms, or the candidates of 20 rules, in one call |
| `self_rules.py` | finds the rules the target declares itself (constraints, invariants, consistency rules); judged and reported separately |
| `prefixes.py` | picks own ID prefixes that do not occur in the documents |
| `judgement.py` | checks on the verdicts themselves, self-audit selection (used by `matrix.py`) |
| `progress.py` | `work/progress.json`, to resume long runs; `start [--fresh]` notes (or sets aside) the results of earlier runs, so a blind test cannot reuse them unnoticed |
| `tracked.py` | tracked changes visible in a PDF (strikeout annotations, lines through text; pdfplumber): `<stem>.current.txt` and `<stem>.changes.json` |
| `model_check.py` | process-model validation, invariant checks (model and document), Mermaid output, version `bump` |
| `doc_diff.py`, `impact.py` | section/ID-level diff between two versions (format noise separated); impact of changes on model nodes, parameters, rules and invariants |
| `graph.py`, `graph_store.py`, `graph_build.py`, `graph_checks.py` | document graph: build, read blocks, check, queries, measurement; format; deterministic skeleton; gate and the queries behind five checks |
| `checks.py`, `scanners.py`, `list_compare.py`, `profiles.py`, `doc_profile.py` | general and profile checks, their candidate finders, list comparison, document types |
| `closers.py` | candidates a script can close by itself (`ok-auto`, with the evidence): `reverse`, `values`, `terms`, profile pattern checks, `groups`, `outcomes`; used by `checks.py`. `closers.py list work/checks/<step>.json` shows which close and why |
| `plan_reads.py` | reading plan: rule → region, matching lines, recorded full-page reads |
| `depth.py`, `cost.py` | what each depth judges; the cost summary of a report |
| `output.py`, `cache.py` | 10-line summaries with the full output in a log file; reuse of unchanged results |
| `code_index.py`, `code_patterns.json` | static index of a code base; the per-language patterns |
| `code_check.py`, `code_scope.py`, `code_trace.py`, `code_link.py` | code-conformance mode: scope, candidates and differences, verdicts and `verify`, graph links |
| `id_patterns.json` | configurable ID regexes and units (English and Turkish labels) |

`templates/` holds the report, rule-register, per-person and model schemas; `reference/steps/` one file per step (at most 4 KB, read only in the cases `SKILL.md` names); `reference/` also `modeling-guide.md` and `pitfalls.md`.

## Known limitations

- No OCR: scanned PDF pages have no text layer; they must be read as images.
- The quality of the model's judgement is not measured by the tests.
- The work grows with the document: every rule, every candidate and every section is judged one by one; `rc.py` only puts many of them into one request.
- Request and character figures come from a scripted replay with ready-made judgements, not from real model runs. The replay shows what is displayed and recorded, not whether a model judges it well.
- A reused register carries over whatever the first run missed or misread, and the model has not read the reference in that run: it sees the quotes of the rules, not the text around them. Use `--fresh` when in doubt.
- Building a process model with two profiles at once can load more than 20 000 bytes of instructions; one profile per run stays below it.
- The graph is the model's inference (the meaning edges) on top of heuristics (the skeleton). It can miss or misread things, which is why verdicts rest on the text. A query that finds nothing proves nothing.
- The graph is not the reading path: on the two short test documents its worst case read more than `search.py` (figures in [`tests/README.md`](tests/README.md)). It feeds the deterministic checks and the update impact. Neither has been measured on a long document.
- Table detection is layout-based without pdfplumber. Multi-column pages need `extract.py --reading-order`.
- The compact view finds headers/footers, paragraphs and repeats from the text layout only (no font sizes): a paragraph whose lines are all short is not joined, and a header that sits deeper than the second line of a page stays shown. Its savings were measured in characters on synthetic PDFs, not in tokens on real ones.
- Candidate finders use word lists and layout: values written in words, lists in running text and anything inside images are missed.
- Tracked changes in PDFs: only strikeout annotations and drawn lines count as deletions.
- Verified on synthetic documents only; try it on your own files before relying on it.

## Testing and development

Development runs in Docker so nothing is installed on the host.

| Command | What it does |
|---|---|
| `make test` | all scenarios end to end |
| `make chat-env-test` | the same in two replicas of a chat sandbox, with both PDF engines, and a classified comparison |
| `make package` | builds `dist/rule-check.zip` (no tests, no `dev/`) |
| `dev/run.sh <cmd>` | any command in the image: no network, read-only root, dropped capabilities |

Scenarios: 1 rule matrix · 1b DOCX, tables, environment · 1c nothing skipped silently · 1d regressions from a real run · 1e any document type · 1f document graph · 1g the `rc.py` flow and its request count · 2 process model and regression. Details in [`tests/README.md`](tests/README.md).

The synthetic tests show that the **scripts** find planted defects, that the gates reject incomplete work and that runs are reproducible. The model-written parts (verdicts, semantic edges) are committed samples written by the authors of the scenarios: they do not show how well a model reads or judges a new document.

CI (`.github/workflows/ci.yml`) runs `make test` on every push and pull request, `make chat-env-test` on `main`, tags and weekly, and attaches the zip to a release on a `v*` tag.

## Dependencies and licenses

See [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

## License

[MIT](LICENSE)
