# Infrastructure

- Maintain a local Docker Compose environment and reproducible service images. Pin and document compatible versions of Spark, the Kafka connector, and other dependencies.
- Pass configuration through environment variables without committing secrets. Document ports, volumes, and startup order.
- Provide persistent locations for PostgreSQL, archives, and checkpoints; describe the consequences of deleting them. Local configuration is not automatically production-ready.
- Check the Compose configuration and service health as far as the available environment allows; do not claim delivery guarantees without verification.
