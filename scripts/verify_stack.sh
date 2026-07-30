#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Created .env from .env.example"
fi

docker compose up -d --build

for _ in {1..45}; do
  if curl -fsS http://localhost:${API_PORT:-8000}/health >/dev/null 2>&1; then
    break
  fi
  sleep 2
done

curl -fsS http://localhost:${API_PORT:-8000}/health >/dev/null
python3 -m pytest -q
python3 scripts/test_background_jobs.py

docker compose logs --no-color worker | tail -n 80 > docs/worker-log-proof.txt

echo
echo "BE-06 verification passed."
echo "Generated docs/background-jobs-proof.txt and docs/worker-log-proof.txt."
