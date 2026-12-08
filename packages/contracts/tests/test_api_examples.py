"""Check the API response examples against the message contracts. Standard library only."""

import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from packages.contracts.src import messages

EXAMPLES = Path(__file__).parents[1] / "examples" / "api"


def example(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def time(text):
    return datetime.strptime(text, messages.TIME_FORMAT)


class ApiExampleTest(unittest.TestCase):
    def test_measurements_are_ordered_messages_inside_the_window(self):
        response = example("measurements")
        end = time(response["generated_at_utc"])
        for kind in ("mag", "plasma"):
            times = []
            for record in response[kind]:
                messages.validate_measurement(record)
                self.assertEqual(record["kind"], kind)
                times.append(time(record["measurement_time_utc"]))
            self.assertEqual(times, sorted(times))
            self.assertTrue(all(end - timedelta(hours=3) <= value < end for value in times))

    def test_latest_measurements_state_their_freshness(self):
        response = example("measurements_latest")
        now = time(response["generated_at_utc"])
        limit = timedelta(seconds=response["stale_after_seconds"])
        for kind in ("mag", "plasma"):
            record = response[kind]["measurement"]
            messages.validate_measurement(record)
            self.assertEqual(record["kind"], kind)
            age = now - time(record["measurement_time_utc"])
            self.assertIs(response[kind]["is_stale"], age > limit)

    def test_forecasts_are_messages_with_is_current(self):
        response = example("forecasts")
        now = time(response["generated_at_utc"])
        times = []
        for item in response["forecasts"]:
            record = dict(item)
            is_current = record.pop("is_current")
            messages.validate_forecast(record)
            self.assertIs(is_current, now < time(record["target_end_utc"]))
            times.append(time(record["forecast_time_utc"]))
        self.assertEqual(times, sorted(times, reverse=True))


if __name__ == "__main__":
    unittest.main()
