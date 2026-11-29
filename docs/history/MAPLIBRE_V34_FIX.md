# MapLibre v34 interaction fix

- Dedicated MapLibre host element prevents the map library from conflicting with React overlay controls.
- Fixed the transparent GeoNetwork SVG background that was intercepting every map mouse event and blocking pan/zoom.
- Search control now has explicit pointer-event and stacking behavior and consumes its own mouse events.
- Map event subscriptions remain stable while zoom/move redraws happen.
- Backend is unchanged.
