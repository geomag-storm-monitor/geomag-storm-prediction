# Linux environment for the historical ML pipeline and the EDA notebook.
# The repository is mounted at /work at run time; no code or data is baked into the image.
FROM python:3.12-slim-bookworm

# PySpark 4.0 needs Java 17; procps provides `ps`, which the Spark launch scripts call.
RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-17-jre-headless procps \
    && rm -rf /var/lib/apt/lists/*

COPY ml/training/requirements-kp.txt /tmp/requirements-kp.txt
COPY ml/notebooks/requirements-kp-eda.txt /tmp/requirements-kp-eda.txt
RUN pip install --no-cache-dir -r /tmp/requirements-kp.txt -r /tmp/requirements-kp-eda.txt

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /work
