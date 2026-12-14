"""Read measurement messages from Kafka and keep them in a Parquet archive.

Spark records its Kafka position in the checkpoint directory, so a restart continues where
it stopped. Repeated deliveries stay in the archive; the forecast counts each event_id once.
"""

import json
import sys

from pyspark.sql import functions as F
from pyspark.sql.types import BooleanType, DateType, StringType, StructField, StructType

from apps.streaming.src.forecast import MEASUREMENT_COLUMNS
from packages.contracts.src import messages

# Every field of a measurement message.
ARCHIVE_COLUMNS = StructType([
    StructField("schema_version", StringType()),
    StructField("kind", StringType()),
    *MEASUREMENT_COLUMNS.fields,
])
# The archive as stored, with its day folders. Reading with this schema gives files written
# before a column was added (by_gsm_nt, #44) that column as null instead of failing.
STORED_COLUMNS = StructType([*ARCHIVE_COLUMNS.fields, StructField("date", DateType())])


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
