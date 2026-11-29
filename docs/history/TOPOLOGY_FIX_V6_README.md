# Maharashtra topology rebuild v6

This version replaces the earlier station-to-corridor graph construction with a topology-first reconstruction:

1. Download the existing rail-network source used by the project.
2. Snap near-identical coordinates.
3. Node the rail geometry at true geometric intersections.
4. Conservatively bridge only very small endpoint gaps (<=150 m).
5. Insert station points into the noded rail graph, including multi-segment attachment when a station lies at a local junction.
6. Collapse the physical rail graph to station-to-station edges by walking through non-station topology nodes.
7. Run topology QA during Docker image build. The image is not produced if the graph has zero junction candidates.

No long-distance synthetic station-to-station edges are created.

## Data provenance

The current project source geometry remains the public railway-network GeoJSON already used by the project. It is **not** represented here as an official Indian Railways vector dataset.

Official references for validation are maintained separately in `../OFFICIAL_DATA_SOURCES.md`:
- Indian Railways Railway Map of India.
- Indian Railways/IRIFM railway system-map index.
- Central Railway official system maps.

These official maps are validation references, not a claim that the public GeoJSON is an official CRIS/Indian Railways vector export.
