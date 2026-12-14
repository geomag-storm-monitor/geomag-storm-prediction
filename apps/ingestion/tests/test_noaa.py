import json
import unittest
from pathlib import Path

from apps.ingestion.src import noaa

SAMPLES = Path(__file__).parents[3] / "data" / "samples"
RECEIVED = "2026-12-08T16:02:00Z"


def sample(name):
    return json.loads((SAMPLES / f"noaa_rtsw_{name}_1m_sample.json").read_text(encoding="utf-8"))


class NormalizeTest(unittest.TestCase):
    def test_only_active_records_of_the_samples_become_messages(self):
        for name, kind in (("mag", "mag"), ("wind", "plasma")):
            with self.subTest(kind):
                result, rejected, missing = noaa.normalize(sample(name), kind, RECEIVED)
                self.assertEqual((len(result), rejected, missing), (5, 0, {}))
                self.assertEqual({message["source"] for message in result}, {"SOLAR1"})
                times = [message["measurement_time_utc"] for message in result]
                self.assertEqual(times, sorted(times))

    def test_fields_units_and_times(self):
        newest = noaa.normalize(sample("wind"), "plasma", RECEIVED)[0][-1]
        self.assertEqual(newest["event_id"], "SOLAR1:plasma:2026-12-08T15:56:00Z:live")
        self.assertEqual((newest["speed_km_s"], newest["density_cm3"]), (474.9, 1.47))
        self.assertEqual(newest["received_at_utc"], RECEIVED)
        newest_mag = noaa.normalize(sample("mag"), "mag", RECEIVED)[0][-1]
        self.assertEqual((newest_mag["bz_gsm_nt"], newest_mag["by_gsm_nt"]), (-0.08, -4.02))

    def test_missing_values_stay_null(self):
        record = {**sample("wind")[0], "active": True, "proton_speed": None, "proton_density": None}
        message = noaa.to_message(record, "plasma", RECEIVED)
        self.assertIsNone(message["speed_km_s"])
        self.assertIsNone(message["density_cm3"])

    def test_a_missing_by_value_stays_null(self):
        record = {**sample("mag")[1], "by_gsm": None}
        message = noaa.to_message(record, "mag", RECEIVED)
        self.assertIsNone(message["by_gsm_nt"])
        self.assertIsNotNone(message["bz_gsm_nt"])

    def test_an_absent_by_field_is_null_and_counted(self):
        good = next(record for record in sample("mag") if record["active"])
        without_by = {key: value for key, value in good.items() if key != "by_gsm"}
        null_by = {**good, "by_gsm": None}
        result, rejected, missing = noaa.normalize([without_by, null_by], "mag", RECEIVED)
        self.assertEqual((len(result), rejected), (2, 0))
        self.assertEqual(missing, {"by_gsm_nt": 1})  # only the absent field, not the null one
        for message in result:
            self.assertIsNone(message["by_gsm_nt"])
            self.assertEqual(message["bz_gsm_nt"], good["bz_gsm"])

    def test_malformed_records_are_counted_and_skipped(self):
        good = next(record for record in sample("mag") if record["active"])
        without_value = {key: value for key, value in good.items() if key != "bz_gsm"}
        bad = [{**good, "time_tag": "yesterday"}, {**good, "bz_gsm": "1.0"}, without_value,
               {**good, "by_gsm": "1.0"}, None]
        result, rejected, missing = noaa.normalize([good, *bad], "mag", RECEIVED)
        self.assertEqual((len(result), rejected, missing), (1, 5, {}))


if __name__ == "__main__":
    unittest.main()
