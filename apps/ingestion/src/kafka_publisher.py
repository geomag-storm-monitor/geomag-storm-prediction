"""Publish measurement messages to Kafka and wait until the broker confirms each one."""

import json

from packages.contracts.src import messages


class KafkaPublisher:
    def __init__(self, bootstrap_servers, timeout=10, producer=None):
        if producer is None:
            # Imported here so that printing and the tests work without the library.
            from confluent_kafka import Producer

            producer = Producer({
                "bootstrap.servers": bootstrap_servers,
                "message.timeout.ms": int(timeout * 1000),  # give up on a message after this
                "linger.ms": 0,  # send at once, without waiting to fill a batch
            })
        self.producer, self.timeout = producer, timeout

    def send(self, message):
        """Send one message. Raise RuntimeError unless the broker confirmed it."""
        outcome = []
        self.producer.produce(
            messages.MEASUREMENT_TOPIC,
            key=message["event_id"],
            value=json.dumps(message),
            on_delivery=lambda error, _: outcome.append(error),
        )
        # produce() only queues the message; flush() waits for the delivery report.
        self.producer.flush(self.timeout + 1)
        if not outcome:
            raise RuntimeError("no delivery report from Kafka")
        if outcome[0] is not None:
            raise RuntimeError(f"Kafka did not accept the message: {outcome[0]}")
