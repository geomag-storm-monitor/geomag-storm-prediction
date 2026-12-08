# NOAA collector. Build from the repository root; the code is copied into the image.
FROM python:3.12-slim-bookworm

COPY apps/ingestion/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    && useradd --create-home app

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY apps/ingestion/src apps/ingestion/src
COPY packages/contracts/src packages/contracts/src
USER app

# SIGINT lets the collector end its loop and log that it stopped.
STOPSIGNAL SIGINT
CMD ["python", "-m", "apps.ingestion.src.collector"]
