# Performance Fix V29 — National Search / Lucknow Freeze

## Problem
Searching a real station such as Lucknow correctly moved the map, but the control dashboard then repeatedly projected every national station and built SVG elements for every national track on each live simulation update. The backend also recomputed freight load by scanning every train for every edge. The combination could freeze the browser and increase server CPU.

## Fix
- `/ws/state` is disabled while the user is on the national landing map; only `/ws/world` is needed there.
- Freight-load recomputation is now O(edges + occupied freight trains), rather than O(edges × trains).
- The real geographic dashboard overlay now renders/projections only the current map viewport plus a small geographic margin. The complete station/edge arrays remain available for dispatch controls.
- Selected off-screen track popups are still preserved.
- No regional Lucknow/Mumbai zone was introduced. The India network remains one unified real network.
- The two synthetic demo servers remain available through the server selector.
