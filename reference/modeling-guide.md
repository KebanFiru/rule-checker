# Process model guide

## What is modelled
The processes in the document: steps, actors, order, conditions (preconditions), durations/amounts/thresholds (parameters), exceptions (on_exception), status values, TBDs, entities.

## Rules
1. **Source is mandatory.** Every process/step/parameter carries `source` (page + ID + short quote). Unsourced information does not enter. An inference not stated in the document gets `assumption: true` and still cites the place it is based on.
2. **Short and complete.** Do not copy sentences; record structure and values. But no value, condition or exception may be dropped ("3 days" and "only if OLA v2 is uploaded" must both be in the model).
3. **Take IDs from the document.** If the document has IDs like PR-7.3 / REQ-3.8 / QA-G.14, use them as node IDs; `impact.py` maps a changed paragraph to a node by ID. If there are no IDs, assign your own and always write `source.quote` (mapping falls back to the quote).
4. **One place per parameter.** A duration/amount/threshold is defined once in `parameters`; steps link to it with `duration.param` and its usages are listed in `used_in`. If the document gives the same concept different values in two places the model errors out → make it a finding of the first report, do not pick one (TBD).
5. **Flow.** `next` is the normal order; `on_exception.goto` is the exception branch. The last step is either at the end of the list or `terminal: true`. For an intentional cycle (retry) set `allow_loop: true` on a step in the cycle.
6. **YAML is the single source of truth.** `.mmd` is auto-generated (`model_check.py check`), never edited by hand.

## Deriving invariants
From the model and the rules derive checkable "must not break" statements: order, same parameter everywhere (param_equal), reachability, must exist, must be absent, cardinality, reference integrity (cross_ref). Each has a source. They are cheap: all of them run on every update. They are never deleted without user approval; if one has to change, report it as a `proposed change`.

## Noise
Line breaks, hyphens, whitespace and footers ("Page N") are noise (`doc_diff.py` lists them separately). They do not count as real changes, but you can read the page with the Read tool to be sure.
