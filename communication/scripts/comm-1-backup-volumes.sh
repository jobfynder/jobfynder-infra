#!/usr/bin/env bash
# Daily backup of COMM-1's Docker named volumes (RabbitMQ, Redis, NPM).
# Keeps the last 14 daily snapshots; older ones are pruned automatically.
set -euo pipefail

BACKUP_ROOT="/opt/jobfynder-backups/comm-1"
STAMP="$(date +%Y%m%d-%H%M%S)"
DEST="${BACKUP_ROOT}/daily-${STAMP}"
RETENTION_DAYS=14

mkdir -p "${DEST}"

for VOLUME in communication_rabbitmq_data communication_redis_data communication_npm_data communication_npm_letsencrypt; do
  docker run --rm     -v "${VOLUME}":/source:ro     -v "${DEST}":/backup     alpine:3     tar -czf "/backup/${VOLUME}.tar.gz" -C /source .
done

find "${BACKUP_ROOT}" -maxdepth 1 -type d -name 'daily-*' -mtime "+${RETENTION_DAYS}" -exec rm -rf {} \;

echo "[$(date -Iseconds)] comm-1 backup complete: ${DEST}" >> "${BACKUP_ROOT}/backup.log"
