import gzip
import io
import unittest
from datetime import datetime, timezone
from unittest import mock

from apps.ingestion.src import noaa
from apps.ingestion.src.collector import Collector

NOW = datetime(2026, 12, 8, 13, 40, tzinfo=timezone.utc)


# Hand-written records with the shape of the NOAA files; the values are test values.
def mag(time_tag, bz=1.18, by=-2.5):
    return {"time_tag": time_tag, "active": True, "source": "SOLAR1", "bz_gsm": bz,
            "by_gsm": by, "overall_quality": 0}


def collector(publish, fetch, urls=None):
    return Collector(publish, fetch=fetch, urls=urls or {"mag": "u"}, now=lambda: NOW)


class CollectorTest(unittest.TestCase):
    def test_each_measurement_is_published_once_with_its_first_value(self):
        files = [[mag("2026-12-08T13:38:00")],
                 [mag("2026-12-08T13:39:00"), mag("2026-12-08T13:38:00", bz=9.0)]]
        sent = []
        running = collector(sent.append, lambda url: files.pop(0))
        self.assertEqual(running.poll(), {"mag": 1})
        self.assertEqual(running.poll(), {"mag": 1})
        self.assertEqual([message["bz_gsm_nt"] for message in sent], [1.18, 1.18])

    def test_a_frozen_old_file_is_not_published_again(self):
        sent = []
        running = collector(sent.append, lambda url: [mag("2026-12-05T10:00:00")])
        with self.assertLogs("ingestion", "WARNING"):
            running.poll()
            running.poll()
        self.assertEqual(len(sent), 1)

    def test_old_measurements_that_left_the_file_are_forgotten(self):
        files = [[mag("2026-12-05T10:00:00")], [mag("2026-12-08T13:39:00")]]
        running = collector(lambda message: None, lambda url: files.pop(0))
        with self.assertLogs("ingestion", "WARNING"):
            running.poll()
        running.poll()
        self.assertEqual(list(running.published["mag"]), ["SOLAR1:mag:2026-12-08T13:39:00Z:live"])

    def test_a_failed_publish_is_retried_on_the_next_poll(self):
        publish = mock.Mock(side_effect=[RuntimeError("broker down"), None])
        running = collector(publish, lambda url: [mag("2026-12-08T13:38:00")])
        with self.assertLogs("ingestion", "ERROR"):
            self.assertEqual(running.poll(), {"mag": None})
        self.assertEqual(running.poll(), {"mag": 1})

    def test_one_failed_file_does_not_stop_the_other(self):
        def fetch(url):
            if url == "bad":
                raise OSError("offline")
            return [mag("2026-12-08T13:38:00")]

        running = collector(lambda message: None, fetch, {"plasma": "bad", "mag": "ok"})
        with self.assertLogs("ingestion", "ERROR"):
            self.assertEqual(running.poll(), {"plasma": None, "mag": 1})

    def test_a_record_without_by_is_published_and_reported(self):
        record = mag("2026-12-08T13:38:00")
        del record["by_gsm"]
        sent = []
        running = collector(sent.append, lambda url: [record])
        with self.assertLogs("ingestion", "WARNING") as logs:
            self.assertEqual(running.poll(), {"mag": 1})
        self.assertEqual((sent[0]["bz_gsm_nt"], sent[0]["by_gsm_nt"]), (1.18, None))
        self.assertIn("by_gsm_nt", logs.output[0])

    def test_stale_data_is_reported(self):
        running = collector(lambda message: None, lambda url: [mag("2026-12-08T12:00:00")])
        with self.assertLogs("ingestion", "WARNING") as logs:
            running.poll()
        self.assertIn("stale", logs.output[0])


class FetchTest(unittest.TestCase):
    def test_attempts_are_bounded(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")) as urlopen:
            with self.assertRaises(OSError):
                noaa.fetch_records("http://example.invalid", attempts=3, retry_delay=0)
        self.assertEqual(urlopen.call_count, 3)

    def test_a_compressed_response_is_read(self):
        response = io.BytesIO(gzip.compress(b'[{"active": false}]'))
        response.headers = {"Content-Encoding": "gzip"}
        with mock.patch("urllib.request.urlopen", return_value=response):
            self.assertEqual(noaa.fetch_records("http://example.invalid"), [{"active": False}])


if __name__ == "__main__":
    unittest.main()
