# Rail Twin — Topology Fix v7

This version fixes the Shapely 2.x STRtree nearest-index compatibility bug that caused the Docker build to fail with:

`TypeError: int() argument must be a string, a bytes-like object or a real number, not 'list'`

The station fallback now uses `STRtree.nearest()` and normalizes scalar/list/numpy return forms before indexing.

No topology data is fabricated. The builder still derives edges from the downloaded rail geometry and only uses the conservative endpoint bridge threshold already defined in the v6 builder.

## Build

```cmd
docker compose down
docker compose build --no-cache backend
```

Stop after the build and inspect the printed topology report. If the build succeeds, start the stack:

```cmd
docker compose up -d
```

Then validate:

```cmd
docker compose exec backend python /app/tools/validate_network.py /app/app/data/maharashtra_full.json
```
