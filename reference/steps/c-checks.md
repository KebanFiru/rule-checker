# C. General and profile checks

Mandatory for every document: `groups lists values reverse terms vague outcomes examples`, plus `profile:<check>` for each check of the selected profiles (`checks.py list`; what each asks is in `reference/profiles/<name>.md`). The scripts only FIND candidates (heuristics): judge every one by reading the place, and add what they missed.

```bash
python3 $S/checks.py scan groups --target work/ex/target.txt --ref work/ex/ref.txt          # right after step 1
python3 $S/checks.py scan all --target work/ex/target.txt --ref work/ex/ref.txt             # after step 3
python3 $S/checks.py verdict <step> work/part.json
python3 $S/checks.py status
```
Part file: `{"<item id>": {"verdict": …}, "+1": {"loc": "p3:L4", "quote": "target text", "verdict": …}, "_review": {"note": "what was looked at"}}`.
`terms`, `vague`, `examples` and profile checks: `ok | finding | tbd | not-applicable`. `groups`, `lists`, `values`, `reverse`, `outcomes`: only their own verdicts below, plus `finding | tbd`. Give the reason in `note` (`tbd` cites TBD-n). `finding` needs `issue`, and `fix` when `result` is ❌ (default) rather than ⚠️; it becomes a violation row `CK-n`, or point `row` at an existing ❌/⚠️ row.

| step | question and its own verdicts |
|---|---|
| `groups` | a rule quantifies over a group ("every/all/each X", "staff", "parties"). `expanded` + `members`: add ONE register row per member (`"parent": "R-004", "member": "advisor"`, same source) and judge each; the parent is ✅ only if all are. `unknown` (target defines no members): parent ❓ or ❌. `not-group` |
| `lists` | the reference enumerates a set. `compared` + `ref_items` (if the found ones are wrong), `target: {loc, items}`, `aliases`; a difference needs `result/issue/fix` or `accepted`. `no-target-list`, `not-a-set` |
| `values` | a number+unit of the target with no counterpart in the reference ("unsourced"). `justified` (quote the target's reason, assumption or source), `sourced` (`ref_loc`, `quote`), `unsourced` (a finding: give `fix`), `not-a-value` |
| `reverse` | the target rests a statement on the reference. `grounded` (`ref_loc`, `quote`: it must really say this), `internal` (quote the target place), `unsupported` (dayanaksız atıf), `assumption` (TBD-n), `not-attribution` |
| `terms` | terms/abbreviations not defined or expanded, one concept under several names, heading/caption/numbering format |
| `vague` | obligations with vague wording or a goal without a criterion |
| `outcomes` | every final output and external record change has a step that produces it: `covered` (quote the step), `finding`, `not-an-outcome`. Uses the process model when there is one. A document that describes no process: skip with that reason |
| `examples` | the same example person, record, date or amount stays consistent (also look at screens and tables: images are not scanned) |

`outcomes`, `examples` and the profile checks may find nothing: then add items yourself, or write `_review`.
A check you cannot do: `progress.py step work/progress.json <step>[,<step>] skipped --reason "…"`. A skip is rejected while the check has candidates or verdicts (`outcomes`: while a process model exists; `groups`: while any registered rule speaks of a group or sub-rules exist).
Document-specific words go to `work/vague_terms.local.json` (keys as in `reference/vague_terms.json`).
