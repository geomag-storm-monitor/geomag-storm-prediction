# Measurement consumer and HTTP API. Build from the repository root; the code is copied into the image.
FROM python:3.12-slim-bookworm

COPY apps/api/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    && useradd --create-home app

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY apps/api/src apps/api/src
COPY packages/contracts/src packages/contracts/src
USER app

# SIGINT lets the consumer leave its Kafka group and the API finish open requests.
# The Compose file replaces CMD to start the API.
STOPSIGNAL SIGINT
CMD ["python", "-m", "apps.api.src.consumer"]
