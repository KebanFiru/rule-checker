---
name: rule-check
description: Check one or more target documents of any kind (requirements, CV, paper, contract, policy, report, proposal; PDF/DOCX) against the rules in reference documents, and optionally judge reviewer comments, in a single exhaustive pass: builds a numbered rule register, checks every rule individually with evidence, runs cross-reference and consistency scripts, inspects page images, and outputs a coverage table plus per-person findings. Runs general checks (group rules, list completeness, unsourced values, attributions, terms, vague wording, outcomes, example data) plus checks of the document-type profile. Builds a queryable document graph. Also keeps a process model of the document as a persistent file and uses it to catch regressions when the document is updated. Also checks statically whether code meets the rules. Use when asked to check code against requirements, to compare a document to a rules/requirements PDF, find violations, evaluate review comments, or check that a document update did not break anything.
---

# rule-check

Check TARGET documents against REFERENCE documents in ONE pass. Nothing is skipped silently: a skip appears in the report with its reason. Finished only when `rc.py finish` says the verification passed.

**Cost is requests × context.** Use `rc.py`. Only `candidates` prints text, each unit once; judge it, and record SEVERAL units in one part (every 3–5 blocks; ≤100 check verdicts), at once when it says `record now`. Always `record … && candidates` in one Bash call. Do not open step files, extracted text or single scripts unless a line below says so.

```bash
RC="python3 <skill-dir>/scripts/rc.py"      # <skill-dir> holds this file; plain python3, never pip install
$RC prep target.pdf --ref ref.pdf [ref2.pdf …] --names "Annex B" … | --no-names [--review r.docx] [--docx-source target.docx] [--from .rule-check/<old>] [--profile p] [--fresh] [--depth quick|standard|full]
$RC candidates                               # the next unit not shown yet
$RC record - <<'EOF' && $RC candidates       # one JSON object; prints counts and rejections only
{…}
EOF
$RC finish [--title "…"]                     # coverage, report, verify, work/deliver/
```
`--names`: EVERY document name the user used. `--fresh`: the user said "from scratch" / "sıfırdan" (nothing earlier is read). `REGISTER REUSED`: rules of an earlier verified run; do not register them again, tell the user. Resuming the same run (or after a lost context): `$RC candidates --again`, never `prep --fresh`.

`--docx-source`: the target's own DOCX when the target is its PDF export. `--from`: the earlier graph, for a new version under another file name. Ask the user if target/reference is unclear, or if a named document is reported `internal-section` or `missing` (cannot ask: the note stays at the top of the report). Tell them which checks this environment cannot run.

## Judge, then record
Part keys, all optional: `block classes rules graph results self_results checks params self_classes self_rules internal internal_md tbd visual audit gaps per_person skip`. Shapes not shown below: `block` the id(s) printed (a list); `checks` `{step:{item:{"verdict","note"}}}`; `params` `{id:{"verdict","note"}}`; `tbd` `[{"id":"TBD-1","text"}]`; `gaps` `{gap:reason}`. A rejected line says why: fix and record only that.

**Document blocks** (each is read once; return `block`).
- Reference: class EVERY `§`: `rule-bearing` | `fact` | `open-question` | `descriptive-only` (reason). "must/shall" or numbers in descriptive text: look again. Rules `{"id":"R-001","source":{"doc","section","loc":"p3:L4"},"type","keywords","importance"}` (`loc` as printed when the rule is that whole line or item; else `page` and `quote`) — atomic (two conditions = two rules), every list item its own rule, the same rule worded twice = two rules; facts `F-001` with `"kind":"fact"` (what the target must not contradict). `keywords`: words the TARGET would use.
- Target and reference, `graph`: what no script sees — `performs`, `uses-param`, `produces`/`consumes`, `shows` (figure/table → example data), `same-as`, `traces-to`, `list` nodes (`attrs.items`); `{"nodes":[{"id","type","label","attrs","src":{"doc","loc":"p4:L2","quote":"≤15 words"}}],"edges":[{"from","to","type","attrs","src"}]}`. Nothing to add: leave it out. The graph is an index, never evidence.
- Target: note contradictions for `internal`.

**Rule blocks.** One result per rule AND fact: ✅ ❌ ⚠️ ➖ ❓ ⚖️ with `evidence`: `@p3:L4` for a target line (the script adds its words); for an absence: where and what you searched. Several ➖ rules may share a key (`R-004,R-007`, `R-010–R-014`).
- ❌/⚠️ need `issue`, `fix` (a real change: never "none" or "team decision"), `severity`, `target_loc`. Never propose making something look done that nobody did.
- ⚖️ = the reference contradicts itself or the team must decide: cite `TBD-n`, define it in `tbd`. ➖ is not for missing things.
- Every missing item has its OWN row; an aggregate row lists them in `members`.
- The printed lines are candidates; the documents you read decide. If neither does: `python3 <skill-dir>/scripts/search.py work/ex/<target>.txt -t "a" -t "b"` (one call).

**Checks** (`checks`): judge every candidate shown, add what the script missed (`"+1"`); `group:<wording>` takes one verdict for all its rules; `"id1,id2"` shares a verdict. What a script can close itself (`ok-auto`) is not shown: it is in the report and sampled by the self-audit. **Parameters** (`params`): `real | false-positive | legitimate-difference | tbd` + note.

**Internal** (`internal_md`, `internal`): references, IDs, values, names, screens against body. Each contradiction `{"id":"IF-1","text","ids":[…],"rules":[…],"param"?,"self_rules"?,"no_rule_reason"?}`, and the rows of its rules mention `IF-n`.
**Own rules** (constraints the target declares): `self_classes` `{id:{"class":"self-rules|not-rules","reason"}}`, `self_rules` `[{"id":"SD-001","doc_id","source":{…}}]`, `self_results`; each violation is an `IF-n`. Never put them in the reference register.

**Visual pass.** Send all Read calls printed (pages parameter) in ONE message. Compare dates, amounts, codes, names, labels in images with body and rules; diagrams with the described flow. `visual`: `[{"page","checked":true,"method":"Read …","findings"}]` — checked only if you looked; otherwise `skipped_reason`.

**Self-audit.** Re-read the cited source of every listed row (not your note), change results first if wrong, then `audit` `{id:{"source":"what was re-read","note"}}`.

## Extraction traps
Merged/split words, hyphens, a table row split by a page break and text inside images are not document errors until verified on the page (Read, pages parameter). Two columns mixed: see `reference/steps/2-deterministic.md` (`--reading-order`). `*.current.txt` = tracked deletions removed; never quote deleted text.

## Report
Review comments are printed by `candidates` after the rules; `finish` puts `per_person` into the report and `work/deliver/`. `finish` assembles it and verifies. If it fails, record what is missing and run it again; never edit gate files to pass. Report in the user's language, quotes in the original; own assumptions marked "ASSUMPTION"; never invent a rule or value; flag proposals touching an immutable document. Hand the user `work/deliver/`.

## Skips
`record` part `{"skip":{step:"reason"}}`. Mandatory (a result or a skip): the general and profile checks, `graph`, `profile`, `identity`, `reference`, `visual`, `params`, `self-rules`, `internal`, `self-audit`.

## Read only in these cases
| when | file |
|---|---|
| target is code (folder, zip, repository): mode with `code-index`, `code-trace`, `code-reverse` | `reference/steps/k-code.md` (instead of the above) |
| `.rule-check/<doc>/process_model.yaml` exists, or a model is asked for | `reference/steps/process-model.md`; to update or fix also `reference/steps/process-model-update.md` |
| the user asks for fixes | `reference/steps/8-fixes.md` |
| `verify` or a command fails and its message is not enough | the step file named for it in `reference/steps/` (`reference/pitfalls.md` for extraction) |

Never change or delete invariants or approved rules without the user's approval: propose it.
