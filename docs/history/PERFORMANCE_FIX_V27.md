# RAIL-TWIN v27 — National Map Density Fix

This release keeps the v26 Docker/runtime architecture and fixes the remaining low-zoom visual-density problem.

## Map behavior
- Zoom 5 and below: only topological hubs / high-degree junctions are eligible, capped at 55 visible nodes with screen-space collision suppression.
- Zoom 6: up to 110 important nodes.
- Zoom 7: up to 240 important nodes.
- Zoom 8+: progressively detailed station rendering.
- Labels remain sparse and collision-checked.
- Train markers shrink at national overview zoom.
- Railway geometry remains real source geometry; no synthetic links or station displacement are introduced.
