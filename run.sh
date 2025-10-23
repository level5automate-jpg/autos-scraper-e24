#!/usr/bin/env bash
set -euo pipefail
export PLAYWRIGHT_BROWSERS_PATH=0
while true; do
  python -m app.scrape_e24 || true
  sleep "${LOOP_SECONDS:-600}"
done
