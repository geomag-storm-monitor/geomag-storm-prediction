# Backend API

- Expose measurements, predictions, and alerts through clear, versioned contracts; live updates may use WebSocket.
- Provide persistence for recent data and alert history according to the PostgreSQL design. Handle event redelivery and consumer restarts.
- Distinguish event time, data freshness, predictions, and observed state. Do not present simulated data as real.
- Simulation operations should be explicit and configurable; design access control before exposing them outside the local environment.
- Test contracts, invalid data, connection failures, and event redelivery.
