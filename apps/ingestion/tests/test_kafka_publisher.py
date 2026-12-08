import json
import unittest

from apps.ingestion.src.kafka_publisher import KafkaPublisher

MESSAGE = {"event_id": "SOLAR1:mag:2026-12-08T15:56:00Z:live", "bz_gsm_nt": -0.08}


class FakeProducer:
    """Stands in for confluent_kafka.Producer; reports the given outcomes on flush."""

    def __init__(self, *outcomes):
        self.outcomes, self.sent, self.callback = list(outcomes), [], None

    def produce(self, topic, key, value, on_delivery):
        self.sent.append((topic, key, value))
        self.callback = on_delivery

    def flush(self, timeout):
        outcome = self.outcomes.pop(0)
        if outcome != "silent":
            self.callback(outcome, None)


class KafkaPublisherTest(unittest.TestCase):
    def test_topic_key_and_value(self):
        producer = FakeProducer(None)
        KafkaPublisher("unused", producer=producer).send(MESSAGE)
        topic, key, value = producer.sent[0]
        self.assertEqual((topic, key), ("solarwind.measurements.v1", MESSAGE["event_id"]))
        self.assertEqual(json.loads(value), MESSAGE)

    def test_an_unconfirmed_message_is_an_error(self):
        for outcome in ("broker down", "silent"):
            with self.subTest(outcome), self.assertRaises(RuntimeError):
                KafkaPublisher("unused", producer=FakeProducer(outcome)).send(MESSAGE)


if __name__ == "__main__":
    unittest.main()
