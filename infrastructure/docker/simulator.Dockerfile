# Simulator. Build from the repository root; the code is copied into the image.
FROM python:3.12-slim-bookworm

COPY apps/simulator/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    && useradd --create-home app

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY apps/simulator/src apps/simulator/src
COPY packages/contracts/src packages/contracts/src
USER app

# It publishes one scenario and exits. Compose passes the scenario as the argument.
ENTRYPOINT ["python", "-m", "apps.simulator.src.simulate"]
CMD ["--help"]
