# Streaming application. Build from the repository root; the code is copied into the image.
FROM python:3.12-slim-bookworm

# PySpark 4.0 needs Java 17; procps provides `ps`, which the Spark launch scripts call.
RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-17-jre-headless procps \
    && rm -rf /var/lib/apt/lists/*

COPY apps/streaming/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    && useradd --create-home app \
    && mkdir /data && chown app /data

# Spark's Kafka connector and the three libraries PySpark does not include. The connector
# version must equal the PySpark version.
ARG MAVEN=https://repo1.maven.org/maven2/org/apache
ARG JARS=/usr/local/lib/python3.12/site-packages/pyspark/jars/
ADD --chmod=644 --checksum=sha256:01b7d9f88a3b8c7ea5420c5ef590a63766d46054440049c8cddd07eb9e77255d \
    ${MAVEN}/spark/spark-sql-kafka-0-10_2.13/4.0.5/spark-sql-kafka-0-10_2.13-4.0.5.jar ${JARS}
ADD --chmod=644 --checksum=sha256:c3bb84a40564bebb5c21bdcd0d75687fcdfc419ce5aae03bd19e6707b01009a6 \
    ${MAVEN}/spark/spark-token-provider-kafka-0-10_2.13/4.0.5/spark-token-provider-kafka-0-10_2.13-4.0.5.jar ${JARS}
ADD --chmod=644 --checksum=sha256:7568b998572d256f0b7bc0afdc1b7a2588b8b08415c62ce314c864a6851ae9d9 \
    ${MAVEN}/kafka/kafka-clients/3.9.1/kafka-clients-3.9.1.jar ${JARS}
ADD --chmod=644 --checksum=sha256:6d3bd18df8410f3e31b031aca582cc109342358a62a2759ebd0c4cdf30d06f8b \
    ${MAVEN}/commons/commons-pool2/2.12.0/commons-pool2-2.12.0.jar ${JARS}

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app \
    ARCHIVE_PATH=/data/archive CHECKPOINT_PATH=/data/checkpoint
WORKDIR /app
COPY apps/streaming/src apps/streaming/src
COPY packages/contracts/src packages/contracts/src
COPY packages/features/src packages/features/src
USER app

# SIGINT asks the application to stop the stream before it exits.
STOPSIGNAL SIGINT
CMD ["python", "-m", "apps.streaming.src.live"]
