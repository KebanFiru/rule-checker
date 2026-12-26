# Test scenarios

Everything runs inside Docker via `dev/run.sh`. Run from the `tests/` directory. Fixture generation needs the
*test* image (adds Pillow and ReportLab from Debian packages): `RULE_CHECK_TARGET=test`. The DOCX fixtures are written by
`tests/docx_mini.py` (standard library only).

## 1. Rule-check scenario (`run/`)
```bash
cd tests; R=../dev/run.sh
RULE_CHECK_TARGET=test $R python /skill/tests/make_fixtures.py fixtures    # rules.pdf (25 rules), target_srs.pdf, review.docx, expected.json
$R python /skill/scripts/extract.py fixtures/target_srs.pdf fixtures/rules.pdf fixtures/review.docx --docx-source fixtures/review.docx -o run/ex
$R python /skill/tests/build_rules.py run/ex/rules.txt run/rules.json rules.pdf
# … workflow in SKILL.md …  then:
$R python /skill/tests/score.py run
```
The target has 12 deliberate rule violations, 3 broken cross-references and 2 screenshot/body mismatches; the review DOCX has
8 comments from 2 people (some valid, some not) and 2 tracked changes. `run/` holds the output of one sample run
(`rules.json`, `results.json`, `report.md`, `per_person.md`, …).

## 1b′. Compact view (`fixtures/compact/`)
`RULE_CHECK_TARGET=test $R python /skill/tests/make_fixtures_compact.py fixtures/compact` writes `manual.pdf`, laid out like a real
specification (running header with one page on another version, `Page N of M` footer, table of contents with dot leaders, wrapped
paragraphs, numbered list, a table whose header repeats). `score_compact.py OUTDIR` checks that nothing is lost (the rendered items, pointers
expanded, give every body row in order; every header/footer template is named in full with its pages and matches its rows), keeps
the differing header, never joins table rows, list items or pages, keeps pointers inside one output, and that a quote from a joined
item cited at its first line passes the graph gate and the check sources. Size against the plain line view the model was shown
before (`L5| text`, `== pN`): `manual.pdf` 19 147 → 17 253 characters (9 % less), `target_long`/`ref_long` 4 % less (ref_long
14 → 13 blocks), `target_ui.pdf` (boilerplate repeated on every page) 60 % less. Characters, not tokens.
The rule blocks print their reading plan compactly (`plan_reads.render_compact`): every evidence line once, with its full location
recoverable (`L8| …` under `== p3`), rule IDs as runs, empty parts left out. Replay of the long pair: rule-block output 96 336 →
81 531 characters (15 % less), everything `candidates` printed 589 859 → 575 054; requests unchanged (38).

## 1c. Nothing skipped silently (`run3/`, `fixtures/coverage/`)
A 14-page target with 6 screens (the screens on pages 11 and 13 contradict the body), a vector-only data model, a reminder period
stated three times with one deviation, an AS-IS reference paragraph with "must" and a fact conflict, and a prompt naming "Ek B"
that exists only as the target's own Appendix B. `score_coverage.py` also runs negative checks: `verify` must reject unopened pages,
unclassified sections, missing verdicts, a removed identity note and stale summaries; it also unit-checks number/unit and caption
recognition (English and Turkish), the process-model comparison and the counting of an incomplete inventory.
The judgement checks are exercised the same way: two required contact details the target lacks (aggregate row R-007 with members),
a payment term the reference states twice (⚖️), an absent open-question fact (F-003), evidence moved to the wrong row, broken
references, the fix wordings that forbid ❌, unbound contradictions and the self-audit. R-003 and F-001 in `run3/` were reworded or
reclassified (F-001 is now ⚖️) to satisfy the new verdict rules. Test runs pass a fixed `--seed` so that outputs are comparable
across environments (the report marks it as supplied by hand); real runs generate one. Own-prefix collisions are tested on temporary
copies of the extracted text. The target's own rules (IC-1…IC-4 on page 8, judged in `self_*.json`) and the extracted-text
check are covered the same way, as are the seven mandatory steps (not run: rejected; skipped with a reason: accepted and counted; skipped although some output needs
the step: rejected with the waiting items listed).
Scenario 1 runs the parameter check and the internal findings and records `identity` (no document named), `reference`, `visual`
and `self-rules` as skipped. `audit_part.json` in `run/` and `run3/` are model-written notes. Regenerate fixtures with
`RULE_CHECK_TARGET=test ../dev/run.sh python /skill/tests/make_fixtures_coverage.py fixtures/coverage`. The visual findings,
classifications and results in `run3/` are model judgements by the session that wrote the key (contaminated); no blind run yet.

## 1d. Regressions from a real run
`score_third_run.py` (part of every run): numbered dates/sentences are not headings, restarted numbering is an appendix, evidence-fit
noise filters and the appended-sentence case (synthetic: the real run's files are not in the repository), root findings, earlier-run
detection and `--fresh`, tracked-change gates and the no-pdfplumber message. `score_tracked.py` (`tracked_test.sh`, pdfplumber image
`chat-env-v2`; run by `make chat-env-test`, not by `make test`) checks detection on `fixtures/tracked/tracked.pdf`
(`make_fixtures_tracked.py OUTDIR`, test image) and on a LibreOffice export of `office.fodt`.

## 1e. Any document type (`score_generic.py`, part of every run)
Five small synthetic documents built at test time with `docx_mini.py`: CV + job posting, contract + company policy, requirements
specification, academic paper + journal guidelines, assignment report + brief. Each has one planted defect for every general check (paper
and report: for every profile check too, each of which must list a candidate); the test asserts that the SCRIPTS list it, that the
right profile is detected (two unclear documents fall back to `generic`), that `verify` demands a judgement for every candidate and
rejects the gate violations (missing sub-rule, unscanned or skipped check with candidates, invented quote, list item not at its place).
The verdicts are written by the test, so nothing here measures how well a model judges; `outcomes` and `examples` depend mostly on
judgement. For the report, only the word limit of the submission format is testable (a DOCX has no page count; file type and pages stay
judgement). It also checks the self-audit over check findings (all planned; 10% of the dismissed ones; refused while unjudged; stale after an
edit). `check_generic_text.py` fails if a file outside `reference/profiles/` and `tests/` carries a constant of one document type.
Scenarios 1, 1b and 1c use the `requirements-spec` profile (detected) and record the general and profile checks as skipped.

## 1f. Document graph (`score_graph.py`, `tests/graph/`, part of every run)
The specification, CV and contract documents of 1e (`generic_scenarios.py`). The semantic edges a model would add are committed in
`tests/graph/*.json`, written by the session that wrote the scenarios, so this shows what the QUERIES find in a given graph, not how
well a model builds one. Asserted: the gate and its negatives; example data, group member, list item and attribution findings;
with/without equivalence; PDF documents (figure and table-row nodes, page gaps; run with pdfplumber and with the layout fallback in
`chat-env-test`); update mode, an uploaded graph without `text/`, `--fresh`, process-model drift.

With/without comparison, what it covers: the check candidates and parameter conflicts of all five 1e documents (no candidate or
conflict is lost; the only extra candidate is the specification's disagreeing status, which no text scanner reads; paper and report
have skeleton graphs only); the parameter conflicts of two PDF pairs; the finished runs of scenarios 1 and 1c, which still verify
with a graph added and whose generated report differs only in the graph lines. Not compared: 1b (extraction and environment), 1d
and 2 (script regressions and the model diff; neither reads the graph). The committed verdicts were not re-judged with the graph.

### Context measurement (`graph.py measure`, characters read per rule, average / worst, 2026-12-03)
| fixture | subgraph + cited pages | `search.py` candidate block | full text |
|---|---|---|---|
| `target_srs.pdf` + `rules.pdf`, 25 rules | 2773 / 5979 | 1630 / 2312 | 3449 |
| `target_ui.pdf` + `ref_policy.pdf` (14 pages) | 2515 / 6213 | 833 / 1926 | 7927 |

Read it plainly: against reading the whole text the graph saves on average (about 20 % and 68 %), but its worst rule reads MORE than
the short first fixture holds, and the `search.py` blocks the skill used before are smaller than both. On documents this small the
graph does not reduce context compared with `search.py`; what it adds is the relations the queries use. Skeleton graphs only (no
semantic edges), no measurement on a long document, and not measured: whether the cited pages contain the evidence.

## 2. Process model / regression scenario (`run2/`, `fixtures/process/`)
```bash
cd tests; R=../dev/run.sh
RULE_CHECK_TARGET=test $R python /skill/tests/make_fixtures_process.py     # process_v1/v2.pdf|docx + expected_v2.json
$R python /skill/scripts/extract.py fixtures/process/process_v1.pdf fixtures/process/process_v2.pdf -o run2/ex
# starting model: fixtures/process/model_v1/ (process_model.yaml, invariants.yaml, rules.json)
M=fixtures/process/model_v1
$R python /skill/scripts/doc_diff.py fixtures/process/process_v1.pdf fixtures/process/process_v2.pdf -o run2/diff.json
$R python /skill/scripts/impact.py --model $M/process_model.yaml --diff run2/diff.json --rules $M/rules.json --invariants $M/invariants.yaml -o run2/impact
$R python /skill/scripts/model_check.py invariants $M/process_model.yaml $M/invariants.yaml --doc run2/ex/process_v2.txt -o run2/inv_v2.json
$R python /skill/tests/score_v2.py run2
```
Changes embedded in v2: 1 expected (SP-2.2 ✅), 1 unpropagated duration (SP-1.5 3→5 days, SP-2.3 still 3 days ⚠️), 1 broken order
(SP-1.4 before SP-1.3 ❌), 1 new step (SP-1.6 🆕), 1 pure line-wrap change (SP-1.2, noise).

## Honesty note
The rule-violation catch rate is contaminated: the model that wrote the answer key also ran the scenario. The deterministic
parts (xref, DOCX comment/tracked-change extraction, coverage verification, diff, impact, invariants) are independent
measurements; `classification.json` and `results.json` are the model's own judgements. For a blind test, give a fresh
session only `fixtures/*.pdf|docx` and run the skill.

## 3. Chat-environment replicas (no Docker wrapper inside)
`bash tests/chat_env_test.sh` (or `make chat-env-test`) builds two images and runs all scenarios in each, once per primary PDF engine
(`pdftotext`, `pypdf`), by calling `python3 scripts/x.py` directly (`tests/run_deterministic.sh`; no `dev/run.sh`, no `python` alias):

| image | Python | pypdf | PyYAML | pdfplumber | poppler | LibreOffice |
|---|---|---|---|---|---|---|
| `chat-env` (`dev/docker/chat-env.Dockerfile`, Debian 13) | 3.13.5 | 5.4.0 | 6.0.2 | – | 25.03.0 | – |
| `chat-env-v2` (`dev/docker/chat-env-v2.Dockerfile`, Ubuntu 24.04 + uv) | 3.13.18 | 6.17.0 | 6.0.3 | 0.11.10 | 24.02.0 | 24.2.7.2 |

`tests/compare_runs.py` classifies every output file: identical, expected environment difference (DOCX visual pass, `--tables`,
environment report, engine metadata), (a) text-extraction-only, (b) finding/verdict difference, (c) script error, and counts the
engine-disagreement warnings. Extra checks in `run_deterministic.sh`: a DOCX variant of the target (`fixtures/target_srs.docx`,
written by `make_docx_variant.py` with three embedded screenshots) is converted by LibreOffice and verified (`check_converted_pdf.py`:
pages, 3 unique images, caption text); tables are checked cell by cell (`check_tables.py`: pdfplumber path in v2, layout fallback in
`chat-env`); `fixtures/stress.fodt` (two columns, justified text, ligatures, bordered table; `make_stress_fodt.py`) is converted to a PDF
and extracted with both engines in both modes. `chat-env-v2` also installs `fonts-liberation` and `fonts-texgyre`, so LibreOffice embeds LiberationSerif (TrueType) + TeXGyreTermes (Type 1) like the Claude chat sandbox. With them the stress PDF reproduces a pypdf ligature problem (`eﬃcient` → `e cient`, and a stray `ffi` glued to `ağır`); `extract.py` repairs such damage using the other engine as evidence (only when the other engine has the correct word and not the damaged form), records every repair in the metadata (`repairs`), and `check_stress_ligatures.py` (plus the unit controls in `check_engine_warning.py`) verifies that the primary text of every engine/mode is clean.
`fixtures/target_srs.docx` and `stress.fodt` are generated separately from
`make_fixtures.py` on purpose, so the committed PDFs (which embed timestamps) are never regenerated.

## Cost, before and after (token savings)

Method: `make test` in a worktree of commit `3d620a1` (before) and in this tree (after), with the same wrapper `sc` of `run_deterministic.sh`,
which records every direct script call in `sc_calls.txt`: characters printed, and the size of a log the output told to read. Findings: every
earlier ✓ line is unchanged. The model's own reading of documents and instructions is not measured; the plan figures are estimates.

| Scenario | Script calls | Shown, before | Shown, after | **To read**, before | **To read**, after | Extra log reads |
|---|---|---|---|---|---|---|
| 1 (specification) | 26 | 10816 | 7614 | 10816 | 9752 | 2 |
| 1, DOCX | 6 | 2088 | 822 | 2088 | 822 | 0 |
| 2 (process model) | 8 | 3686 | 3468 | 3686 | 4110 | 1 |
| 3 (interface PDF) | 24 | 8040 | 6976 | 8040 | 10018 | 3 |
| total | 64 | 24630 | 18880 | 24630 | **24702** | 6 |

**Quiet scripts do not save reading on these scenarios.** A command whose output is the thing to read (search, checks, parameter and visual
scans, self-audit plan) shows 10 lines and then has to be read from its log: the same characters, plus a summary, plus one more file read.
Only commands whose long output nobody needs to read gain. The scenarios are small; this was not measured on a long document.

| Scenario 3, visual pass | before | after |
|---|---|---|
| pages opened as images | 11 | 8 |
| Read calls (sent in one message) | 1 | 3 |

The saving comes from the ranges: pages without anything to look at were already outside the inventory, but a range used to span them.

| Reading plan (characters of target text) | rules | plan | whole text |
|---|---|---|---|
| 1 (2 short pages, 15 document-wide rules) | 25 | 1481 | 1481 |
| 3 (14 pages) | 12 | 3020 | 6837 |

On a short document with document-wide rules the plan reads the whole text: no saving there.

| Instruction text (bytes) | before | after |
|---|---|---|
| SKILL.md | 10114 | 10622 |
| reference/steps/*.md | 41081 | 45316 |

The instructions did **not** get smaller: they grew (code mode and the new commands).

Graph subgraph (±3 line windows) against `search.py`, characters per rule, average / worst: specification PDF graph 1268 / 3562,
search 1630 / 2312, full 3449; interface PDF graph 1533 / 4050, search 833 / 1926, full 7927. The graph is therefore not the reading path.

## Cost model: requests and context (`request_model.py`, `score_rc.py`)

A request costs about as much as the context it carries, so the measure is **requests**, **characters that enter the context** and **Σ context** (what is in the context at each request, added up). Shorter script output alone does not show in it.

Counting rules, the same for both flows (fixed before measuring):
- A request is one model response with tool calls. Independent calls in one message are one request; writing a part and running the script that records it is one request (one command).
- Reading a step file, a profile file, a log a script told to read, a reading plan or document text is a request, with its characters. Several files named by one output are one request.
- All page images of the visual pass go in one message. Image content is not counted as characters.
- The old flow (release `d414f51`: its own scripts, step files and templates) is replayed generously: consecutive script calls of one step are one command, each document is read once.
- Both flows get the same ready-made judgements (answer key or committed samples). `SKILL.md` itself is in neither column of characters read.

The old flow and `rc.py` are really run; the grouping into requests follows the rules above, so request figures are a model, not a count from real model runs. One real run of the old release on a 150-page document used 49 requests, while this replay gives 121 for the long pair: the replay includes the graph blocks and every rule block of 20, which that run (an earlier release or a smaller register; not verified) evidently did not have. Compare the columns with each other, not with that run.

Measured 2026-12-04 (`s1`: scenario 1 documents; `s3`: scenario 1c documents; `long`: generated pair, target 150 pages with 55 screen pages, reference 120 pages with 150 rules):

| Pair | Requests | Characters read | Instruction bytes | Image Read calls | Σ context |
|---|---|---|---|---|---|
| s1 | 48 → 8 (−83%) | 91 609 → 34 759 | 60 518 → 9 751 | 1 → 1 | 2.80M → 0.19M |
| s3 | 47 → 8 (−83%) | 92 975 → 33 369 | 60 518 → 9 751 | 3 → 1 | 2.81M → 0.19M |
| long | 121 → 35 (−71%) | 1 082 170 → 681 702 | 54 423 → 9 087 | 55 → 3 | 59.8M → 13.6M |

Reproduce: `mkdir old && git archive d414f51 scripts reference templates SKILL.md | tar -x -C old`, then `dev/run.sh python3 /skill/tests/request_model.py /work/out --old /work/old`.

On the long pair most of the characters are the two documents themselves (about 500 000), read once in both flows. The 150 rules came in blocks of 50, 8, 27, 50 and 15: what fits one output, not the count of 50, set the size of most blocks. Instruction bytes (`instructions.py`, always under 20 000): document run about 9 000–9 800, building a process model up to 19 345, update 14 354, code 17 599 (requirements profile).

What "no finding lost" means here (asserted by `score_rc.py`, part of every run): on the long pair every rule gets the verdict of the answer key, the target line deciding each rule is printed in that rule's block, both sides of the planted contradiction (pages 3 and 142) are in one block, and every screen page is offered for viewing; on s1 (run with its review document) 9 finding checks of `score.py` hold for the `rc.py` run, including the extraction artifact, the review comments and their verdicts; on s3 the 11 finding checks of `score_coverage.py` do. The other lines of those scorers test the one-script-at-a-time setup (skipped gates, copies without a graph) and are not asserted. The code-conformance and process-model modes still use the single scripts: their request counts are unchanged and not measured. The scripted «model» judges from the key: this does not show that a model reads the shown text correctly. The long pair has no planted table or screen-image defect.

### Packed units, short parts, reused register (2026-12-26)
Same replay, the commit before (`ce332d3`) and this tree measured the same way (`request_model.new_flow`; `requests` here counts what
`figures` counts, so it differs from the table above):

| Pair | Requests | Characters read | Σ context |
|---|---|---|---|
| s1 | 13 → 8 | 34 690 → 34 402 | 0.26M → 0.20M |
| s3 | 13 → 8 | 29 119 → 28 831 | 0.22M → 0.17M |
| long | 38 → 34 | 648 025 → 641 644 | 14.6M → 12.5M |
| long, second run on the same reference | 38 → 22 | 648 025 → 338 860 | 14.6M → 4.4M |

The last row has no «before» of its own: the old code reused nothing, so it is compared with a first run. Short parts: with the
scripted model writing `@p3:L4` instead of retyping up to 60 characters of the line, the parts sent on the long pair went from 70 707
to 64 420 characters (9 % less; its notes are canned). Not measured: `source.loc` (the scripted model still sends quotes; on the 150
rules quote + page are about 9 500 characters, a location about 2 300), tokens, and whether a model judges a packed output or a reused
register as well. `score_rc.py` asserts reuse with another target (a reference graph node placed in the cache by the test is added to
the new graph), no reuse with `--fresh`, another reference or a reference inside the target, the pointers into joined lines, and the
rejected locations (unknown line, wrong section, two rules on one line). Graph edges between a model node of the reference and a
script-made node are not kept in the cache.

## Code conformance (`score_code.py`)

A Python + TypeScript code base in `tests/code/` with seven planted defects: a missing requirement, a wrong constant, a missing
authorisation check, a state missing from an enumeration, an undocumented endpoint, an untested requirement, a refusal the document does not
allow. The scripts find or point at them; **the verdicts are hand-written samples**, so the scenario does not measure how well a model judges.
Also covered: one person's part of a real per-person file, archive entries leaving the folder, links, dependency folders, nothing of the code
being run, the verdict gate, skip rejection, and the graph's code links across a document update.
