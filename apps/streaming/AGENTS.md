# Stream processing

- Use Spark Structured Streaming and the shared contract and feature definitions. Match the Kafka connector version to the Spark version.
- Define event time, windows, watermark, missing and late data handling, and durable checkpoints explicitly. Document the effects of restarts and Kafka retention.
- Include time, model and feature versions, provenance, and simulation status in results. Distinguish probability, threshold, and alert decision.
- Account for retries, duplicates, and independent sink failures; do not assume atomicity across sinks.
- Test feature consistency with batch processing, window boundaries, missing values, and late events. Verify the feasibility of Spark operations before adopting them.
