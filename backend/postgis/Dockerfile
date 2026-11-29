# Standalone image for the ETL loader. Deliberately not merged into the
# main backend/Dockerfile: the running simulator has no reason to carry a
# psycopg2 dependency, and this tool has no reason to carry FastAPI/uvicorn.
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY load_postgis.py .

ENTRYPOINT ["python", "load_postgis.py"]
