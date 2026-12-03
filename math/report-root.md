# Report Root

## Purpose

The report root is one SHA-256 value that commits to a run's whole lineage
graph. `dataown verify` recomputes it to detect any edit to `graph.json`, and a
later run can cite an earlier run's root as its parent ("roots of past reports").

Implementation: `src/dataown/lineage/graph.py`.

## Definitions

- `H(x)`: SHA-256 of bytes `x`, as lowercase hex.
- `C(v)`: canonical JSON of `v`: sorted keys, `,` and `:` separators, UTF-8, NaN rejected.
- `D_node`, `D_edge`, `D_root`: domain-separation prefixes
  `dataown/node/v1\0`, `dataown/edge/v1\0`, `dataown/root/v1\0`.

```text
h(node) = H(D_node || C(node))
h(edge) = H(D_edge || C(edge))
root    = H(D_root || join("\n", sort(h(n) for n in nodes) ++ ["|"] ++ sort(h(e) for e in edges)))
```

Domain prefixes stop a node record from ever hashing to the same value as an
edge record or a root. The `|` separator stops a node hash list from being read
as an edge list.

## Properties

1. **Order independence.** Sorting the leaf hashes makes the root independent of
   the order nodes and edges are stored or discovered.
2. **Location independence.** Nodes hold POSIX paths relative to the source
   root, so moving or re-checking-out the same files yields the same root
   (tested in `test_report_root_is_independent_of_checkout_location`).
3. **Run independence.** Run id, timestamps and absolute paths live in the
   manifest, not in the graph. Two runs over identical inputs share a root,
   which later enables caching and deduplication.
4. **Tamper evidence.** Changing any field of any node or edge changes its leaf
   hash and therefore the root (tested in `test_tampered_graph_is_detected`).

## Limits

- The root covers `graph.json` only. `REPORT.md` is a rendering of the graph and
  is not hashed into the root; later slices will hash report artifacts into the
  manifest so they can be verified too.
- The root proves integrity, not authorship. Anyone who can rewrite both
  `graph.json` and `run-manifest.json` can produce a consistent forgery. Signing
  roots is a separate, later decision.
- This is a flat commitment over sorted leaves, not a Merkle tree. Proving that a
  single node is included needs the full leaf list. That is fine at current graph
  sizes; switch to a Merkle tree only if partial proofs become a requirement.

## Versioning

Changing `C`, a domain prefix or the leaf layout changes every root. Do it only
with a new `v2` prefix and a schema version bump, and keep `verify` able to
check `v1` roots.
