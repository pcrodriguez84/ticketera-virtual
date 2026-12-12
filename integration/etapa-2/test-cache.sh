#!/usr/bin/env bash
# Desde la raíz del repo. No acepta un DSN externo. Requiere redis-server en PATH.
set -eu
: "${ASSISTANT_TEST_PG_BIN:?binarios de PG17}" "${EVENT_PYTHON:?python del entorno de Event}"
command -v redis-server >/dev/null
tmp=$(mktemp -d)
pg=$ASSISTANT_TEST_PG_BIN
"$pg/initdb" -D "$tmp/data" -U admin -A trust -E UTF8 >/dev/null
"$pg/pg_ctl" -D "$tmp/data" -l "$tmp/pg.log" -o "-h '' -k '$tmp'" -w start
trap '"$pg/pg_ctl" -D "$tmp/data" -m fast -w stop && rm -rf -- "$tmp"' EXIT
export PGHOST="$tmp" PGPORT=5432
export EVENT_SERVICE_TEST_ADMIN_DATABASE_URL="postgresql+psycopg://admin@/postgres"
(cd services/event-service && "$EVENT_PYTHON" -m pytest -q -ra \
    tests/test_catalog_cache_invalidation.py tests/test_catalog_cache_aside.py)
