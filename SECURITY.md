# Security policy

## Reporting a vulnerability

Do not disclose suspected vulnerabilities, credentials, or sensitive exploit details in public issues or pull requests. A private reporting channel has not yet been established for this project and must be documented here by the maintainers before this policy can accept reports. If GitHub private vulnerability reporting is enabled, use the repository's **Security** tab to submit a private report.

## Handling secrets and data

Do not commit credentials, private data, or sensitive logs. Use environment variables or an appropriate secret manager for real credentials; `.env.example` must contain placeholders only. Treat local Docker Compose configuration as a development setup, not a production security configuration. Kafka uses plaintext listeners and publishes its host port only on loopback (`127.0.0.1:9092`). PostgreSQL is published only on `127.0.0.1:5432`, and its password comes from the untracked `infrastructure/compose/.env`. The HTTP API has no authentication and is published only on `127.0.0.1:8000`. Restrict access to simulation and administrative operations before exposing services outside a trusted local environment.

The optional dashboard is published only on `127.0.0.1:8080`. Keep that binding on loopback because the dashboard proxies requests to the unauthenticated API.

The optional Spark Standalone training services communicate on their own Compose network. They publish no ports to the host. The driver mounts the training table read-only, and the driver and workers share only the cluster output directory. Keep this development cluster on a trusted host.
