# 3. Traceability

Read by REGION, judge by RULE: a part of the target is read once, then every rule looking at it gets its own result and its own evidence:
✅ Compliant (evidence: page/ID in target) | ❌ Violation | ⚠️ Partial | ➖ Not applicable (reason) | ❓ Cannot verify (what is missing) | ⚖️ Reference contradiction / team decision

```bash
python3 $S/plan_reads.py plan work/ex/target.txt --rules work/rules.json      # work/read_plan.md: region → rules, matching lines ±2
python3 $S/plan_reads.py full-page work/ex/target.txt --page 3 --rule R-007 --reason "…"   # only when the lines do not decide it
```
The reading path is `search.py`; the plan only groups it. Go through it region by region; document-wide rules (every …, prohibitions, formats) get the hits of their terms over the whole text, and an absence is recorded as «searched: terms, no hit». Read a whole page only through `full-page` (the reason is recorded and counted). A rule without a candidate, a doubtful one or an absence is searched (`search.py`) before the verdict. `evidence` cites a text place (page/line/ID), never only the plan or the graph.

`verify` enforces these; read `3-verdicts.md` before recording the first block.

Record in blocks (`rc.py` prints up to 50 rules at a time; by hand, 20). More candidates for a block come from one command (`search.py … --rules work/rules.json --block N`, or `--all-blocks` once) and read `work/candidates_part_NN.md`; collect further search terms and run them in ONE `search.py -t … -t …` call instead of one grep per term. After each block write the part as JSON and record it (checkpoint; work can resume even if the context fills up):
```json
{"R-001":{"result":"✅","evidence":"p4 REQ-2.1 heading present"},
 "R-002":{"result":"❌","evidence":"…","target_loc":"p7 REQ-3.8","issue":"…","fix":"…","severity":"high"}}
```
When resuming (new session/context) run `status` first and continue with the remaining rules. Empty `evidence` is rejected. For "absence" violations write where you looked. `matrix.py skeleton work/rules.json work/ex/target.txt -o work/matrix` gives the same hints as one CSV/MD matrix for all rules. The candidate list (skeleton / search.py) is only a hint; even with no candidate, search the target for the rule.
