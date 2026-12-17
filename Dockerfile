# syntax=docker/dockerfile:1

# Official rclone image, pinned by version and multi-arch digest. Dependabot proposes updates.
FROM rclone/rclone:1.76.1@sha256:62dae32d3bf7a5d665b6bdb184ae8a154f94a4ef3481de0172d9f25768166134 AS base
RUN apk add --no-cache curl jq python3 py3-paho-mqtt
COPY src/ /app/
RUN chmod 0755 /app/*.sh && mkdir -p /data
ENV DATA_DIR=/data \
    TZ=UTC
VOLUME ["/data"]
ENTRYPOINT ["/app/entrypoint.sh"]

# Unit tests run inside the real runtime environment: docker build --target test .
FROM base AS test
COPY tests/unit/ /tests/unit/
RUN sh /tests/unit/run.sh
RUN python3 /tests/unit/test_mqtt.py

FROM base AS runtime
