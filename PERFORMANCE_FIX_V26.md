# RAIL-TWIN v26 performance fix

The national map previously resent the complete national topology (stations, curved edge geometry, trains, logs and operational state) over `/ws/world` every 550 ms and rendered thousands of SVG nodes. That combination caused severe browser/main-thread lag.

v26 changes:
- `/ws/world` sends immutable topology once (`world_static`) and compact live train/incident deltas (`world_delta`) thereafter.
- National map overlay uses a single HTML canvas instead of thousands of SVG DOM nodes.
- Station canonicalization uses spatial buckets instead of an O(N²) coordinate scan.
- National labels are zoom-gated and collision-suppressed.
- Train positions remain on the real edge geometry; no visual fan-out/displacement is introduced.
- Existing `/api/world` remains backward-compatible as a one-shot full snapshot.

This does not alter the underlying real railway geometry or invent links.
