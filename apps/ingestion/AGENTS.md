# Data ingestion

- Isolate the NOAA client; URLs, polling frequency, and retry limits must be configurable.
- Validate responses and normalize times to UTC and units according to the shared contract. Account for independent plasma and magnetic field measurement times; document how they are joined.
- Handle missing values, duplicates, delays, network failures, and stale readings. Avoid unbounded retries.
- Publish Kafka events with source, measurement time, identifier, and mode. Do not assume automatic exactly-once delivery.
- Test parsers and failures using recorded or simulated responses without requiring NOAA access.
