# Sub-agent batch hand-off

DataOwn splits evidence into batches of at most 5 or 10 packets (the run's
`fan_in`) and at most about 2,000 tokens each, so no sub-agent prompt can overflow.
A packet is one source summary or one column profile. Sources appear as aliases
(`source-1`), never file names. Sensitive columns carry counts only.

## Roles

| Role | Who | Gets | Hands back |
|---|---|---|---|
| Profiler | DataOwn sandbox process, one per file | One file | Measured column profile, or a quarantine |
| Batch analyst | DataOwn's deterministic analyst; optionally your sub-agent | One batch | Findings citing packet ids |
| Synthesizer | DataOwn | 5 or 10 children | Merged findings, totals recomputed from facts |
| Coordinator | You (the main agent) | Batch list | Assignments, then a summary for the user |

## Contract for each sub-agent

1. Call `get_batch(run_id, batch_id)` for exactly one batch.
2. Analyze only those packets. Do not invent values that are not in them.
3. Call `submit_batch_analysis(run_id, batch_id, analyst="<your-id>", findings=[...])`
   with at most 20 findings, each:

   ```json
   {"claim": "under 500 characters", "evidence": ["pkt:..."], "severity": 0}
   ```

   Severity: 0 info, 1 note, 2 warning, 3 critical. Optional
   `"confidence": "AMBIGUOUS"` when unsure.
4. Return `accepted` and `rejected` to the coordinator.

DataOwn rejects any finding that cites a packet outside the batch. Accepted
external findings are labeled `INFERRED` (or `AMBIGUOUS`) with
`analyst: external:<id>`, and stored in the run annex. They never change the
report root, because only deterministic code produces MEASURED facts.
