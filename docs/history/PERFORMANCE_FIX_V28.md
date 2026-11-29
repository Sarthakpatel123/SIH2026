# Performance Fix V28

- Disabled Leaflet zoom/fade animations on the national map to prevent transient blank/black tile frames during rapid zoom.
- Throttled national canvas redraws to ~30 FPS during rapid interactions.
- Added defensive redraw recovery around canvas painting.
- Stabilized the overlay canvas as a compositor layer.
- No railway topology or station data was changed.
