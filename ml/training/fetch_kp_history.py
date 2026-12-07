"""Discover DSCOVR daily files and pin the historical dataset in a local manifest."""

import argparse
import hashlib
import json
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import local
from urllib.parse import urlencode, urlparse

import requests

ARCHIVE = "https://archive.data.noaa.gov/satellite-spaceweather"
GFZ = "https://datapub.gfz.de/download/10.5880.Kp.0001/Kp_definitive"
NS = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}
PRODUCTS = {"m1m": "MAG/m1m", "f1m": "FC/f1m"}
DAY_FILE = re.compile(
    r"oe_(m1m|f1m)_dscovr_s(\d{8})000000_e\2(?:235959|235900)_p(\d{14})_pub\.nc\.gz"
)
CLIENT = local()


def fetch(url):
    if not hasattr(CLIENT, "session"):
        CLIENT.session = requests.Session()
    for attempt in range(4):
        try:
            response = CLIENT.session.get(url, timeout=(12, 45))
            response.raise_for_status()
            return response.content
        except requests.HTTPError as error:
            if error.response.status_code < 500 and error.response.status_code != 429:
                raise
            if attempt == 3:
                raise
        except (requests.Timeout, requests.ConnectionError):
            if attempt == 3:
                raise
        time.sleep(2 ** attempt)


def list_objects(prefix):
    query = {"list-type": "2", "prefix": prefix}
    while True:
        page = ET.fromstring(fetch(f"{ARCHIVE}?{urlencode(query)}"))
        for item in page.findall("s3:Contents", NS):
            yield item.findtext("s3:Key", namespaces=NS), int(item.findtext("s3:Size", namespaces=NS))
        token = page.findtext("s3:NextContinuationToken", namespaces=NS)
        if not token:
            break
        query["continuation-token"] = token


def discover_year(product, year, first_day, last_day):
    prefix = f"DSCOVR/DSCOVR/{PRODUCTS[product]}/{year}/"
    selected = {}
    for key, size in list_objects(prefix):
        name = key.rsplit("/", 1)[-1]
        match = DAY_FILE.fullmatch(name)
        if not match:
            if name.startswith(f"oe_{product}_") and size:
                raise ValueError(f"Unrecognized daily DSCOVR filename: {key}")
            continue
        day = datetime.strptime(match[2], "%Y%m%d").date()
        if first_day <= day <= last_day:
            previous = selected.get(day)
            if previous is None or match[3] > previous[0]:
                selected[day] = (match[3], {"product": product, "url": f"{ARCHIVE}/{key}", "bytes": size})
    return [entry for _, entry in sorted(selected.values(), key=lambda item: item[1]["url"])]


def pin(entry, cache):
    name = Path(urlparse(entry["url"]).path).name
    path = cache / name
    listed_size = entry.get("bytes")
    if path.exists() and (listed_size is None or path.stat().st_size == listed_size):
        content = path.read_bytes()
    else:
        content = fetch(entry["url"])
        if listed_size is not None and len(content) != listed_size:
            raise ValueError(f"Catalog size mismatch for {entry['url']}")
        if entry["product"] != "kp_def" and not content.startswith(b"\x1f\x8b"):
            raise ValueError(f"Invalid gzip response for {entry['url']}")
        with NamedTemporaryFile(dir=cache, delete=False) as pending:
            pending.write(content)
        temporary = Path(pending.name)
        try:
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return {**entry, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("kp_history.json"))
    parser.add_argument("--cache", type=Path, default=Path("data/raw/kp-history"))
    parser.add_argument("--manifest", type=Path, default=Path("data/raw/kp-history/manifest.json"))
    parser.add_argument("--workers", type=int, default=16)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    if args.manifest.exists():
        raise FileExistsError(f"Reuse the pinned manifest or choose a new path: {args.manifest}")
    start = datetime.fromisoformat(config["forecast_start_utc"])
    end = datetime.fromisoformat(config["forecast_end_utc"])
    first_day = (start - timedelta(hours=3)).date()
    last_day = (end - timedelta(hours=3, microseconds=1)).date()
    jobs = [
        (product, year, first_day, last_day)
        for year in range(first_day.year, last_day.year + 1)
        for product in PRODUCTS
    ]
    args.cache.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        entries = [
            {"product": "kp_def", "url": f"{GFZ}/Kp_def{year}.wdc"}
            for year in range(start.year, (end - timedelta(microseconds=1)).year + 1)
        ]
        for job, results in zip(jobs, executor.map(lambda job: discover_year(*job), jobs)):
            print(f"{job[1]} {job[0]}: {len(results)} daily objects", flush=True)
            entries.extend(results)
        print(f"Pinning {len(entries)} input files", flush=True)
        pinned = []
        for entry in executor.map(lambda entry: pin(entry, args.cache), entries):
            pinned.append(entry)
            if len(pinned) % 500 == 0:
                print(f"{len(pinned)}/{len(entries)} files verified", flush=True)
    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        dir=args.manifest.parent, mode="w", encoding="utf-8", delete=False
    ) as output:
        json.dump({**config, "inputs": pinned}, output, indent=2)
        output.write("\n")
    pending = Path(output.name)
    try:
        pending.replace(args.manifest)
    finally:
        pending.unlink(missing_ok=True)
    print(args.manifest, flush=True)


if __name__ == "__main__":
    main()
