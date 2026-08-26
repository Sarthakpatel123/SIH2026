FROM python:3.12-slim

WORKDIR /app

# Install dependencies first (cached layer)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source
COPY app ./app
COPY tools ./tools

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

# Non-root user for security
RUN useradd -m appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/servers')"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
