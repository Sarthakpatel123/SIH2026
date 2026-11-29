FROM python:3.12-slim

WORKDIR /app

# Unbuffered stdout: without this, `python script.py` inside a Docker RUN
# step buffers all print() output until the process exits (RUN isn't a
# real terminal), so a long-running build looks completely silent even
# while it's actively working. This makes progress print live instead.
ENV PYTHONUNBUFFERED=1

# Install dependencies first (cached layer)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy only what the heavy geodata builds actually need -- NOT the whole
# app/ tree. This is deliberate: build_full_maharashtra.py, build_full_india.py,
# and validate_network.py import nothing from the app package (stdlib +
# shapely only), so their real dependency surface is just these files. If we
# instead did `COPY app ./app` before these RUN steps (as an earlier version
# of this Dockerfile did), Docker's layer cache invalidates on ANY change
# anywhere in app/ -- including unrelated code like main.py or a zone file --
# which would force both multi-hour unary_union builds to re-run from
# scratch on every `docker compose up --build`, forever. Scoping the COPY to
# just these inputs means the cache for this expensive stage only breaks
# when the geodata or the builder scripts themselves change.
COPY tools ./tools
COPY app/data/maharashtra.geojson ./app/data/maharashtra.geojson
COPY app/data/india_stations.geojson ./app/data/india_stations.geojson
COPY app/data/india_railways.geojson ./app/data/india_railways.geojson

# Build the Maharashtra geodata artifact at IMAGE BUILD time, not container
# start time. This was previously chained into the runtime CMD with `&&`,
# which meant a flaky download or an unreachable Gist at *boot* would take
# down the entire backend (every region, not just Maharashtra) because
# app/network_catalog.py imports network_maharashtra_full.py unconditionally,
# and that module raises on import if maharashtra_full.json is missing.
# Building it here means: (1) runtime never depends on network access,
# (2) a bad build fails `docker build`, loudly, instead of failing silently
# in production at container restart, (3) the artifact ships baked into the
# image like every other region's data file already does.
RUN python tools/build_full_maharashtra.py
RUN python tools/validate_network.py /app/app/data/maharashtra_full.json

# Same reasoning applies to the full-India geodata artifact: build it here,
# at image-build time, so a missing/broken build never takes down the
# running backend (app/network_catalog.py imports network_india_full.py
# unconditionally too). Unlike Maharashtra, this one has no network step --
# build_full_india.py reads the pre-extracted OSM GeoJSON files shipped in
# app/data/ (india_stations.geojson, india_railways.geojson) directly, so
# the build is fully offline. It is however ~20x the geometry Maharashtra
# has (100k+ track fragments), so this step is slow and memory-hungry --
# if `docker build` gets OOM-killed here, raise Docker's build memory limit
# (Docker Desktop: Settings -> Resources -> Memory) rather than assuming
# the script is broken.
#
# FORCE_SERIAL_UNION: diagnostic toggle for the national-scale fragmentation
# bug (parallel_union's tiled union is the leading suspect -- see its
# docstring in build_full_india.py). Default 0 keeps the fast tiled path.
# Set to 1 to bypass tiling and confirm/rule out that hypothesis by
# comparison: `docker compose build --build-arg FORCE_SERIAL_UNION=1 backend`.
# Expect this to be markedly slower than the tiled path when set to 1.
ARG FORCE_SERIAL_UNION=0
ENV FORCE_SERIAL_UNION=${FORCE_SERIAL_UNION}
RUN python tools/build_full_india.py
# Looser fragmentation thresholds than the Maharashtra check above: at
# national scale, disconnected islands (isolated narrow-gauge lines, gauge
# breaks, metro systems, OSM gaps between states) are expected even from a
# correct build, so the single-state defaults (20 components / 50% largest)
# would fail a legitimately fine graph. Allow up to 150 components and
# accept a dominant component covering as little as 15% of all stations.
RUN python tools/validate_network.py /app/app/data/india_full.json 150 0.15 national

# NOW copy the rest of the application source. This intentionally comes
# AFTER the heavy builds above -- it does not overwrite the generated
# maharashtra_full.json / india_full.json (COPY only adds/overwrites files
# that exist in the host source tree; those two are build outputs that only
# ever exist inside the image, so they're untouched here). This is the layer
# that actually changes during normal development, and it's cheap.
COPY app ./app

# Non-root user for security
RUN useradd -m appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/servers')"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
