# Dashboard

- The target stack is React, TypeScript, and time-series charts. Use the API and system contracts; do not connect the interface directly to Kafka.
- Display units, measurement time and freshness, connection status, data source, and whether data is simulated.
- Clearly distinguish forecasts from observed conditions and official alerts; do not call a Dst threshold G1.
- Handle missing data, loading, errors, and reconnection. Do not rely on color or sound alone for alerts; sound should be optional.
- Check accessibility, keyboard operation, and behavior at different screen widths.
