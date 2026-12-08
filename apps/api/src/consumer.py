"""Read measurement messages from Kafka and store them in PostgreSQL.

A Kafka offset is committed only after its message was stored or rejected. A database or
Kafka failure ends the program, and the next start reads the uncommitted messages again.
"""

import json
import logging
import os
from collections import Counter

import psycopg
from confluent_kafka import Consumer

from apps.api.src import store
from packages.contracts.src import messages

# Kafka remembers the reading position under this name.
GROUP_ID = "measurement-storage"
log = logging.getLogger("consumer")


def store_next(consumer, connection, timeout=1.0):
    """Handle at most one message. Return "stored", "duplicate", "rejected" or None."""
    record = consumer.poll(timeout)
    if record is None:  # nothing arrived within the timeout
        return None
    if record.error():  # a notice from Kafka, not a message
        log.warning("Kafka: %s", record.error())
        return None
    try:
        added = store.save_measurement(connection, json.loads(record.value()))
        outcome = "stored" if added else "duplicate"
    # A message that can never be stored is skipped, so that it does not block later ones.
    except (TypeError, ValueError, psycopg.DataError) as error:
        log.warning("rejected the message at offset %d: %s", record.offset(), error)
        outcome = "rejected"
    consumer.commit(message=record, asynchronous=False)
    return outcome


def run(consumer, connection):
    counts = Counter()
    while True:
        outcome = store_next(consumer, connection)
        if outcome:
            counts[outcome] += 1
        elif counts:  # caught up: report once instead of once per message
            log.info("stored %d, duplicates %d, rejected %d",
                     counts["stored"], counts["duplicate"], counts["rejected"])
            counts.clear()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # The password comes from PGPASSWORD, which psycopg reads by itself.
    with psycopg.connect(
        host=os.environ.get("PGHOST", "127.0.0.1"),
        user=os.environ.get("PGUSER", "geomag"),
        dbname=os.environ.get("PGDATABASE", "geomag"),
        autocommit=True,
    ) as connection:
        store.create_tables(connection)
        consumer = Consumer({
            "bootstrap.servers": os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "127.0.0.1:9092"),
            "group.id": GROUP_ID,
            "enable.auto.commit": False,  # this program commits, after storing
            "auto.offset.reset": "earliest",  # a new group starts with the oldest message
        })
        consumer.subscribe([messages.MEASUREMENT_TOPIC])
        log.info("reading %s", messages.MEASUREMENT_TOPIC)
        try:
            run(consumer, connection)
        except KeyboardInterrupt:
            log.info("stopped")
        finally:
            consumer.close()


if __name__ == "__main__":
    main()
