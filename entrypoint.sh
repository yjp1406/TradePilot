#!/usr/bin/env bash
set -euo pipefail

# Create tables and seed reference data only if the DB is empty.
# Idempotent: a restart against an existing DB is a no-op.
python -m app.bootstrap

# Serve. PORT lets PaaS platforms (Render, Railway, Fly) inject their port;
# default 8000 for local/compose. No --reload in production.
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
