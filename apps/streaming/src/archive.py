"""Read measurement messages from Kafka and keep them in a Parquet archive.

Spark records its Kafka position in the checkpoint directory, so a restart continues where
it stopped. Repeated deliveries stay in the archive; the forecast counts each event_id once.
"""

import json
import logging
import os
import signal
import sys

from pyspark.sql import SparkSession, functions as F
from pyspark.sql.types import BooleanType, StringType, StructField, StructType

from apps.streaming.src.forecast import MEASUREMENT_COLUMNS
from packages.contracts.src import messages

# Every field of a measurement message.
ARCHIVE_COLUMNS = StructType([
    StructField("schema_version", StringType()),
    StructField("kind", StringType()),
    *MEASUREMENT_COLUMNS.fields,
])
log = logging.getLogger("streaming")


def is_valid(value):
    """Check one Kafka value against measurement-v1."""
    try:
        messages.validate_measurement(json.loads(value))
        return True
    except (TypeError, ValueError) as error:
        print(f"rejected a message: {error}", file=sys.stderr, flush=True)
        return False


def archive_rows(records):
    """Turn Kafka records into archive rows. Invalid messages are left out."""
    check = F.udf(is_valid, BooleanType())
    return (
        records.select(F.col("value").cast("string").alias("value"))  # Kafka delivers bytes
        .where(check("value"))
        .select(F.from_json("value", ARCHIVE_COLUMNS).alias("message"))
        .select("message.*")
        .withColumn("date", F.to_date("measurement_time_utc"))  # one folder per day
    )


def start_archive(spark, bootstrap_servers, archive, checkpoint, trigger="1 minute"):
    """Start the streaming query that appends new messages to the archive."""
    records = (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", bootstrap_servers)
        .option("subscribe", messages.MEASUREMENT_TOPIC)
        .option("startingOffsets", "earliest")  # only without a checkpoint
        # After a long stop Kafka may have deleted unread messages: warn and continue.
        .option("failOnDataLoss", "false")
        .load()
    )
    return (
        archive_rows(records).coalesce(1)  # one file per batch
        .writeStream.format("parquet")
        .option("path", archive)
        .option("checkpointLocation", checkpoint)
        .partitionBy("date")
        .trigger(processingTime=trigger)
        .start()
    )


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("py4j").setLevel(logging.WARNING)
    spark = (
        SparkSession.builder.appName("solar wind stream")
        .master(os.environ.get("SPARK_MASTER", "local[2]"))
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.shuffle.partitions", "2")
        .config("spark.ui.enabled", "false")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")
    archive = os.environ.get("ARCHIVE_PATH", "data/archive/measurements")
    query = start_archive(
        spark,
        os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "127.0.0.1:9092"),
        archive,
        os.environ.get("CHECKPOINT_PATH", "checkpoints/measurement-archive"),
        os.environ.get("TRIGGER", "1 minute"),
    )
    log.info("archiving %s to %s", messages.MEASUREMENT_TOPIC, archive)
    # PySpark's own Ctrl+C handler fails while the program waits, so only note the request.
    stop_requests = []
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, lambda *_: stop_requests.append(True))
    reported = None
    try:
        while not stop_requests and not query.awaitTermination(1):
            progress = query.lastProgress
            if progress and progress["numInputRows"] and progress["batchId"] != reported:
                reported = progress["batchId"]
                log.info("batch %d: read %d messages", reported, progress["numInputRows"])
        query.stop()
        log.info("stopped")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
