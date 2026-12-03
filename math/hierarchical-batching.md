# Hierarchical Batching and Coverage

## Purpose

DataOwn recursively combines evidence nodes in groups of 5 or 10. This note defines the expected tree size and prevents the batching rule from being misapplied to every raw row.

## Definitions

- `n`: number of sanitized leaf evidence packets
- `b`: maximum fan-in, either 5 or 10
- `L`: number of synthesis levels above the leaves
- `N_k`: number of nodes at level `k`, where `N_0 = n`

## Tree depth

For balanced grouping:

```text
N_k = ceil(n / b^k)
L = ceil(log_b(n))
```

The process stops at the smallest `L` where `N_L = 1`.

## Maximum synthesis calls

If every non-leaf node requires one synthesis call:

```text
C(n, b) = sum from k=1 to L of ceil(n / b^k)
```

For a perfectly full tree where `n = b^L`:

```text
C(n, b) = (n - 1) / (b - 1)
```

This explains why evidence packets must be analytical summaries rather than raw rows. Processing one million rows as five-row LLM batches would create roughly 250,000 synthesis calls even before retries, which is impractical and unnecessary.

## Packet rule

Structured data should first become deterministic facts such as:

- schema and quality profile
- bounded category summaries
- quantile and distribution summaries
- anomaly candidates
- relationship or segment summaries

The batch tree operates on these packets. Raw rows remain local source evidence and are retrieved only when a permitted local interaction needs them.

## Token constraint

Fan-in is necessary but not sufficient. For packet token estimates `t_i`, prompt overhead `h`, and model budget `B`, every batch must satisfy:

```text
count(batch) <= b
h + sum(t_i) <= B
```

If five packets exceed `B`, the planner must split them. It must never truncate evidence silently.

## Coverage

Let each child node have source coverage set `S_i`. Parent coverage is:

```text
S_parent = union(S_i for each accepted child)
```

If failed children are excluded, the parent records:

```text
coverage_ratio = |S_parent| / |S_expected|
```

Set cardinality may mean rows, document units, or weighted source units depending on the source adapter. The unit must be stored explicitly.

## Accuracy limitation

Small fan-in reduces context pressure but does not guarantee accuracy. Hierarchical summarization can lose minority findings or amplify an early interpretation. DataOwn mitigates this through:

- deterministic facts that bypass narrative rollups;
- complete child IDs on every parent;
- contradiction and omission checks;
- coverage reporting;
- preservation of minority and ambiguous findings;
- source-level lineage for final claims.

## Test consequences

- The planner must produce an acyclic tree with one final root.
- Every non-root node must have a path to the root unless quarantined.
- No synthesis node may exceed fan-in or token budget.
- Parent coverage must equal the union of accepted child coverage.
- Measured totals must be recomputed from facts, never summed from generated prose.
