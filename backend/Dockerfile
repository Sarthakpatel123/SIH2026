FROM python:3.12-slim

WORKDIR /app

# Unbuffered stdout so build/run logs stream live.
ENV PYTHONUNBUFFERED=1

# Dependencies first (cached layer).
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY tools ./tools
COPY app ./app

# The national network (app/data/india_full.json) is committed to the repo.
# It is built by tools/build_full_india.py from the gzipped OpenStreetMap
# extract in app/data/ in about a minute. Rebuild it inside the image only
# when asked:
#   docker compose build --build-arg REBUILD_NETWORK=1 backend
# Either way the image refuses to build if the network is fragmented
# (more than 5 pieces, or a largest piece under 95% of stations).
ARG REBUILD_NETWORK=0
RUN if [ "$REBUILD_NETWORK" = "1" ]; then python tools/build_full_india.py; fi \
 && python tools/validate_network.py app/data/india_full.json 5 0.95

# Non-root user for security
RUN useradd -m appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/servers')"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
