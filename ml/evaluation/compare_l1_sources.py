"""Compare SOLAR1 and IMAP solar wind with NASA OMNI (Wind) as hourly means at L1 measurement time.

Supports the source survey (#42): the new model learns from OMNI, while the app reads SOLAR1 live
with ACE and IMAP as backups. Reads NOAA SWFO SOLAR1 MAG L3 science and SWiPS L3 files, NASA IMAP
MAG L2 (GSM) and SWAPI L3a proton files, and OMNI HRO 1-min ASCII files with the per-record bow
shock shift removed. Only solar wind measurements are compared; no Kp label is read. Statistics
before 2026 are reported apart, because January-October 2026 is the test period of the new model.
"""

import argparse
import gzip
from datetime import UTC, datetime
from pathlib import Path

import netCDF4
import numpy as np

from ml.evaluation import compare_wind_sources as wind

START = datetime(2025, 11, 1, tzinfo=UTC)
END = datetime(2026, 10, 29, tzinfo=UTC)
TEST_START = datetime(2026, 1, 1, tzinfo=UTC)
SOLAR1_EPOCH = datetime(1958, 1, 1, tzinfo=UTC)
# A minute needs one valid sample; an hour needs 30 valid minutes from every source.
MIN_MINUTES_PER_HOUR = 30
PROTON_MASS_FACTOR = 1.6726e-6  # n [cm^-3] * v^2 [km^2/s^2] * this = pressure [nPa]
FIELDS = ("bt_nt", "by_gsm_nt", "bz_gsm_nt", "speed_km_s", "density_cm3", "temperature_k", "pressure_npa")
RATIO_FIELDS = ("bt_nt", "speed_km_s", "density_cm3", "temperature_k", "pressure_npa")
OMNI_1MIN_COLUMNS = 46
# SWFO MAG data_quality_summary: 0 good, 1 degraded, 2 bad. A minute with any bad second is dropped.
SOLAR1_MAG_BAD = 2


def minute_index(seconds_since_start):
    return np.floor(np.asarray(seconds_since_start, dtype=float) / 60).astype(np.int64)


def minute_means(minute, values, size):
    """Mean of samples per minute on [0, size); minutes without samples are NaN."""
    minute = np.asarray(minute)
    values = np.asarray(values, dtype=float)
    ok = (minute >= 0) & (minute < size) & np.isfinite(values)
    sums = np.bincount(minute[ok], weights=values[ok], minlength=size)
    counts = np.bincount(minute[ok], minlength=size)
    with np.errstate(invalid="ignore", divide="ignore"):
        means = sums / counts
    means[counts == 0] = np.nan
    return means


def with_pressure(minutes):
    minutes["pressure_npa"] = PROTON_MASS_FACTOR * minutes["density_cm3"] * minutes["speed_km_s"] ** 2
    return minutes


def empty_minutes(size, names):
    return {name: np.full(size, np.nan) for name in names}


def read_solar1_mag(paths, start, end):
    size = wind.minutes_since(end, start)
    out = empty_minutes(size, ("bt_nt", "by_gsm_nt", "bz_gsm_nt"))
    offset = (start - SOLAR1_EPOCH).total_seconds()
    for path in paths:
        with netCDF4.Dataset(path) as dataset:
            if not dataset["time_min"].units.startswith("Microseconds since 1958-01-01"):
                raise ValueError(f"Unexpected time units in {path}")
            if dataset["b_gsm_min"].units != "nT":
                raise ValueError(f"Unexpected field units in {path}")
            seconds = np.ma.filled(dataset["time_min"][:].astype(float), np.nan) / 1e6 - offset
            field = np.ma.filled(dataset["b_gsm_min"][:].astype(float), np.nan)
            second_minutes = minute_index(np.ma.filled(dataset["time_sec"][:].astype(float), np.nan) / 1e6 - offset)
            summary = np.asarray(dataset["flags_summary"][:])
        bad_minutes = set(second_minutes[summary >= SOLAR1_MAG_BAD].tolist())
        index = minute_index(seconds)
        keep = np.isfinite(seconds) & (index >= 0) & (index < size) & ~np.isin(index, list(bad_minutes))
        bt = np.sqrt(np.sum(field ** 2, axis=1))
        for name, series in (("bt_nt", bt), ("by_gsm_nt", field[:, 1]), ("bz_gsm_nt", field[:, 2])):
            out[name][index[keep]] = series[keep]
    return out


def read_solar1_swips(paths, start, end):
    """SWiPS L3 has no quality flags and stores missing values as 0; values <= 0 are dropped."""
    size = wind.minutes_since(end, start)
    names = {"speed_km_s": "speed_proton", "density_cm3": "n_proton", "temperature_k": "T_proton"}
    samples = {name: ([], []) for name in names}
    offset = (start - SOLAR1_EPOCH).total_seconds()
    for path in paths:
        with gzip.open(path, "rb") as stream:
            payload = stream.read()
        with netCDF4.Dataset(Path(path).name, memory=payload) as dataset:
            if not dataset["time_utc"].units.startswith("microseconds since 1958-01-01"):
                raise ValueError(f"Unexpected time units in {path}")
            index = minute_index(np.asarray(dataset["time_utc"][:], dtype=float) / 1e6 - offset)
            for name, variable in names.items():
                values = np.ma.filled(dataset[variable][:].astype(float), np.nan)
                values[values <= 0] = np.nan
                samples[name][0].append(index)
                samples[name][1].append(values)
    out = {}
    for name, (indices, values) in samples.items():
        out[name] = (minute_means(np.concatenate(indices), np.concatenate(values), size) if indices
                     else np.full(size, np.nan))
    return with_pressure(out)


def read_solar1_swips_l2_uncorrected(paths, start, end):
    """SWiPS L2 uncorrected proton moments; the corrected fields are fill in these files.

    Used only where L3 is empty. The L2 flags have no documented meaning, so they are not applied.
    """
    size = wind.minutes_since(end, start)
    parts = {name: ([], []) for name in ("speed_km_s", "density_cm3", "temperature_k")}
    offset = (start - SOLAR1_EPOCH).total_seconds()
    for path in paths:
        with gzip.open(path, "rb") as stream:
            payload = stream.read()
        with netCDF4.Dataset(Path(path).name, memory=payload) as dataset:
            if not dataset["sweep_mid_time"].units.startswith("microseconds since 1958-01-01"):
                raise ValueError(f"Unexpected time units in {path}")
            index = minute_index(np.asarray(dataset["sweep_mid_time"][:], dtype=float) / 1e6 - offset)
            velocity = np.ma.filled(dataset["proton_v_uncorr_gsm"][:].astype(float), np.nan)
            series = {"speed_km_s": np.sqrt(np.sum(velocity ** 2, axis=1)),
                      "density_cm3": np.ma.filled(dataset["proton_n_uncorr"][:].astype(float), np.nan),
                      "temperature_k": np.ma.filled(dataset["proton_t_uncorr"][:].astype(float), np.nan)}
        for name, values in series.items():
            values = values.copy()
            values[values <= 0] = np.nan
            parts[name][0].append(index)
            parts[name][1].append(values)
    out = {name: minute_means(np.concatenate(i), np.concatenate(v), size) if i else np.full(size, np.nan)
           for name, (i, v) in parts.items()}
    return with_pressure(out)


def tt2000_to_seconds(epoch, start):
    import cdflib

    return (cdflib.cdfepoch.to_datetime(epoch).astype("datetime64[ns]").astype(np.int64) / 1e9
            - start.timestamp())


def cdf_values(cdf, name):
    values = np.asarray(cdf.varget(name), dtype=float)
    fill = cdf.varattsget(name).get("FILLVAL")
    if fill is not None:
        values[np.isclose(values, float(np.asarray(fill).ravel()[0]))] = np.nan
    return values


def read_imap_mag(paths, start, end):
    import cdflib

    size = wind.minutes_since(end, start)
    parts = {name: ([], []) for name in ("bt_nt", "by_gsm_nt", "bz_gsm_nt")}
    for path in paths:
        cdf = cdflib.CDF(str(path))
        if cdf.varattsget("b_gsm").get("UNITS") != "nT":
            raise ValueError(f"Unexpected field units in {path}")
        index = minute_index(tt2000_to_seconds(cdf.varget("epoch"), start))
        field = cdf_values(cdf, "b_gsm")
        good = np.asarray(cdf.varget("quality_flags")) == 0
        field[~good] = np.nan
        for name, series in (("bt_nt", np.sqrt(np.sum(field ** 2, axis=1))), ("by_gsm_nt", field[:, 1]),
                             ("bz_gsm_nt", field[:, 2])):
            parts[name][0].append(index)
            parts[name][1].append(series)
    return {name: minute_means(np.concatenate(i), np.concatenate(v), size) if i else np.full(size, np.nan)
            for name, (i, v) in parts.items()}


def read_imap_swapi(paths, start, end):
    import cdflib

    size = wind.minutes_since(end, start)
    names = {"speed_km_s": "proton_sw_speed", "density_cm3": "proton_sw_density", "temperature_k": "proton_sw_temperature"}
    parts = {name: ([], []) for name in names}
    for path in paths:
        cdf = cdflib.CDF(str(path))
        index = minute_index(tt2000_to_seconds(cdf.varget("epoch"), start))
        good = np.asarray(cdf.varget("swp_flags")) == 0
        for name, variable in names.items():
            values = cdf_values(cdf, variable)
            values[~good] = np.nan
            parts[name][0].append(index)
            parts[name][1].append(values)
    out = {name: minute_means(np.concatenate(i), np.concatenate(v), size) if i else np.full(size, np.nan)
           for name, (i, v) in parts.items()}
    return with_pressure(out)


def read_omni_1min(paths, start, end):
    """OMNI 1-min values at measurement time (record centre minus the bow shock shift), on a minute grid."""
    import pandas as pd

    size = wind.minutes_since(end, start)
    rows = np.concatenate([pd.read_csv(path, sep=r"\s+", header=None, usecols=range(OMNI_1MIN_COLUMNS)).to_numpy(float)
                           for path in paths])
    keep = (rows[:, 0] >= start.year) & (rows[:, 0] <= end.year)
    parsed = wind.parse_omni(rows[keep], start, cadence_minutes=1)
    measured = parsed["measured_minute"]
    ok = np.isfinite(measured)
    index = np.full(len(measured), -1, dtype=np.int64)
    index[ok] = np.floor(measured[ok]).astype(np.int64)
    out = {name: minute_means(index, parsed["values"][name], size) for name in wind.FIELDS}
    out["spacecraft"] = parsed["spacecraft"]
    return with_pressure(out)


def hourly(minutes):
    return {name: wind.hourly_means_from_minutes(series, MIN_MINUTES_PER_HOUR)
            for name, series in minutes.items() if name in FIELDS}


def compare_pair(reference, other, split_hour):
    """Statistics of other against reference, for all hours and before/after the test period start."""
    result = {}
    for name in FIELDS:
        if name not in reference or name not in other:
            continue
        before = np.arange(len(reference[name])) < split_hour
        result[name] = {
            "all": wind.pair_statistics(reference[name], other[name], name in RATIO_FIELDS),
            "before_2026": wind.pair_statistics(np.where(before, reference[name], np.nan), other[name], name in RATIO_FIELDS),
            "2026": wind.pair_statistics(np.where(before, np.nan, reference[name]), other[name], name in RATIO_FIELDS),
        }
    return result


def coverage(hourly_values):
    return {name: int(np.isfinite(series).sum()) for name, series in hourly_values.items()}


def compare(raw, start, end):
    files = {
        "solar1_mag": sorted((raw / "solar1" / "mag-l3_science").glob("sci_mag-l3_solar1_*_pub.nc")),
        "solar1_swips": sorted((raw / "solar1" / "swips-l3").glob("oe_swips-l3_solar1_*.nc.gz")),
        "solar1_swips_l2": sorted((raw / "solar1" / "swips-l2").glob("oe_swips-l2_solar1_*.nc.gz")),
        "imap_mag": sorted((raw / "imap" / "mag-l2-norm-gsm").glob("imap_mag_l2_norm-gsm_*.cdf")),
        "imap_swapi": sorted((raw / "imap" / "swapi-l3a-proton-sw").glob("imap_swapi_l3a_proton-sw_*.cdf")),
        "omni": sorted(p for p in (raw / "omni").glob("omni_min*.asc") if start.year <= int(p.stem[-4:]) <= end.year),
    }
    if not files["omni"]:
        raise FileNotFoundError(f"No OMNI 1-min files for {start.year}-{end.year} in {raw / 'omni'}")
    omni = hourly(read_omni_1min(files["omni"], start, end))
    solar1 = hourly({**read_solar1_mag(files["solar1_mag"], start, end),
                     **read_solar1_swips(files["solar1_swips"], start, end)})
    solar1_l2 = hourly(read_solar1_swips_l2_uncorrected(files["solar1_swips_l2"], start, end))
    imap = hourly({**read_imap_mag(files["imap_mag"], start, end), **read_imap_swapi(files["imap_swapi"], start, end)})
    split_hour = wind.minutes_since(TEST_START, start) // 60
    return {
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "range_utc": [start.isoformat(), end.isoformat()],
        "test_period_start_utc": TEST_START.isoformat(),
        "inputs": {name: {"files": len(paths), "first": paths[0].name if paths else None,
                          "last": paths[-1].name if paths else None} for name, paths in files.items()},
        "omni_files_sha256": {path.name: wind.sha256(path) for path in files["omni"]},
        "parameters": {
            "min_minutes_per_hour": MIN_MINUTES_PER_HOUR,
            "solar1_mag": "b_gsm_min; minutes with any second of data_quality_summary = 2 (bad) dropped",
            "solar1_swips": "speed_proton, n_proton, T_proton; no quality flags in L3, values <= 0 dropped",
            "solar1_swips_l2": "proton_*_uncorr where L3 is empty; corrected fields are fill; undocumented flags not applied",
            "imap_mag": "b_gsm with quality_flags = 0, averaged per minute",
            "imap_swapi": "proton_sw_speed, proton_sw_density, proton_sw_temperature with swp_flags = 0",
            "omni": "HRO 1-min, record centre minus the per-record time shift",
            "pressure": f"{PROTON_MASS_FACTOR} * n * v^2 nPa from each source's own density and speed",
            "labels": "no Kp or other label is read",
        },
        "hourly_coverage": {"omni": coverage(omni), "solar1": coverage(solar1),
                            "solar1_l2_uncorrected": coverage(solar1_l2), "imap": coverage(imap)},
        "comparison": {
            "solar1_vs_omni": compare_pair(omni, solar1, split_hour),
            "imap_vs_omni": compare_pair(omni, imap, split_hour),
            "solar1_vs_imap": compare_pair(imap, solar1, split_hour),
            "solar1_l2_uncorrected_vs_omni": compare_pair(omni, solar1_l2, split_hour),
            "solar1_l2_uncorrected_vs_imap": compare_pair(imap, solar1_l2, split_hour),
        },
    }


def summary(report):
    lines = []
    for pair, fields in report["comparison"].items():
        lines.append(f"{pair}:")
        for name, periods in fields.items():
            cells = []
            for period, stats in periods.items():
                if stats.get("hours", 0) < 3:
                    cells.append(f"{period} n={stats.get('hours', 0)}")
                    continue
                ratio = f" ratio {stats['median_ratio']:.2f}" if "median_ratio" in stats else ""
                cells.append(f"{period} n={stats['hours']} r={stats['correlation']:.2f} diff {stats['median_difference']:.2f}{ratio}")
            lines.append(f"  {name:14} " + " | ".join(cells))
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--start", default=START.date().isoformat(), help="UTC date, inclusive")
    parser.add_argument("--end", default=END.date().isoformat(), help="UTC date, exclusive")
    parser.add_argument("--output", type=Path, default=Path("data/processed/source-comparison/l1_sources.json"))
    args = parser.parse_args()
    start = datetime.fromisoformat(args.start).replace(tzinfo=UTC)
    end = datetime.fromisoformat(args.end).replace(tzinfo=UTC)
    report = compare(args.raw_dir, start, end)
    wind.write_report(args.output, report)
    print(summary(report))
    print(f"Report: {args.output}")


if __name__ == "__main__":
    main()
