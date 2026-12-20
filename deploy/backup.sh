#!/usr/bin/env bash
# Базанинг кунлик нусхаси (сўнгги 14 таси сақланади). cron: 17 3 * * * /opt/doju/deploy/backup.sh
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p backups
docker compose exec -T db pg_dump -U doju doju | gzip > "backups/doju-$(date +%F).sql.gz"
ls -1t backups/doju-*.sql.gz | tail -n +15 | xargs -r rm --
