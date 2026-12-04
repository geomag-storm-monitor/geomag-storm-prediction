# Data contracts

- Define and document measurement, prediction, and alert schemas as shared producer and consumer contracts.
- Include schema version, event identifier, UTC timestamps, units, source, and simulation status. Describe optional fields and missing-value behavior.
- Evaluate schema changes for backward compatibility; update producers, consumers, and examples alongside each change.
- Do not combine prediction, alert decision, and observed state in a single ambiguous field.
