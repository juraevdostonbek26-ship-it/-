#!/usr/bin/env bash
# Янги версияни олиб, қайта ишга тушириш (база сақланади)
set -euo pipefail
cd "$(dirname "$0")/.."
git pull --ff-only
cd deploy
docker compose up -d --build
docker compose ps
