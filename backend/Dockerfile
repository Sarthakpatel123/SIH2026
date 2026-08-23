<<<<<<< HEAD
FROM python:3.12-slim

WORKDIR /app

# Install dependencies first (cached layer)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source
COPY app ./app

# Non-root user for security
RUN useradd -m appuser
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/servers')"

=======
FROM python:3.11-slim

WORKDIR /app

# ortools' CP-SAT solver ships a native extension that dynamically links against
# libgomp (OpenMP) and libstdc++. Neither is guaranteed to be present on the
# slim base image, and its absence causes an ImportError deep inside
# `import ortools.sat.python.cp_model` (surfaces as a bare traceback through
# importlib with no obvious "ortools" mention). Install them explicitly.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 libstdc++6 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY app ./app

EXPOSE 8000

>>>>>>> 6e93335da0a43e7fcee79e4ee033f024fd6e4b16
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
