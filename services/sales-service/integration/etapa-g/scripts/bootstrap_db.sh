#!/usr/bin/env bash
set -euo pipefail

: "${ETAPA_G_ADMIN_PASSWORD:?missing admin password}"
: "${ETAPA_G_EVENT_MIGRATOR_PASSWORD:?missing Event migrator password}"
: "${ETAPA_G_EVENT_APP_PASSWORD:?missing Event app password}"
: "${ETAPA_G_SALES_MIGRATOR_PASSWORD:?missing Sales migrator password}"
: "${ETAPA_G_SALES_APP_PASSWORD:?missing Sales app password}"

export PGPASSWORD="$ETAPA_G_ADMIN_PASSWORD"

psql \
  --host=postgres-etapa-g \
  --username=etapa_g_admin \
  --dbname=postgres \
  --set=ON_ERROR_STOP=1 \
  --set=event_migrator_password="$ETAPA_G_EVENT_MIGRATOR_PASSWORD" \
  --set=event_app_password="$ETAPA_G_EVENT_APP_PASSWORD" \
  --set=sales_migrator_password="$ETAPA_G_SALES_MIGRATOR_PASSWORD" \
  --set=sales_app_password="$ETAPA_G_SALES_APP_PASSWORD" \
  <<'SQL'
REVOKE ALL ON DATABASE postgres FROM PUBLIC;

CREATE ROLE event_migrator
  LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOREPLICATION NOBYPASSRLS PASSWORD :'event_migrator_password';
CREATE ROLE event_app
  LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOREPLICATION NOBYPASSRLS PASSWORD :'event_app_password';
CREATE ROLE sales_migrator
  LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOREPLICATION NOBYPASSRLS PASSWORD :'sales_migrator_password';
CREATE ROLE sales_app
  LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOREPLICATION NOBYPASSRLS PASSWORD :'sales_app_password';

CREATE DATABASE event_service OWNER event_migrator;
CREATE DATABASE sales_service OWNER sales_migrator;

REVOKE ALL ON DATABASE event_service FROM PUBLIC;
REVOKE ALL ON DATABASE sales_service FROM PUBLIC;

GRANT CONNECT ON DATABASE event_service TO event_migrator, event_app;
GRANT CONNECT ON DATABASE sales_service TO sales_migrator, sales_app;
SQL
