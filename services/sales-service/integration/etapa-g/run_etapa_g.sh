#!/usr/bin/env bash
set -euo pipefail

BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$BASE/../../../.." && pwd)"
IDENTITY_BRANCH="origin/feature/identity-service"

OUR_COMPOSE_STARTED=0
IDENTITY_STARTED=0
NETWORK_CREATED=0
IDENTITY_SRC=""
RUN_ID=""
ETAPA_G_PROJECT=""
ETAPA_G_NETWORK=""
IDENTITY_PROJECT=""

fail() {
  printf 'ERROR: %s\n' "$*" >&2
  exit 1
}

rand() {
  python3 -c 'import secrets; print(secrets.token_urlsafe(24))'
}

cleanup() {
  local rc=$?
  set +e
  if [ "$rc" -ne 0 ] && [ -n "$IDENTITY_SRC" ] && [ -d "$IDENTITY_SRC" ]; then
    mkdir -p "/tmp/etapa-g-$RUN_ID"
    {
      identity_dc logs --no-color --tail 200 prepare postgres-integration setup identity
      dc logs --no-color --tail 200 postgres-etapa-g db-bootstrap event-service-migrate sales-service-migrate db-grants event-service-api sales-service-api smoke prepare-users
    } >"/tmp/etapa-g-$RUN_ID/logs.txt" 2>&1
    printf 'Logs captured at /tmp/etapa-g-%s/logs.txt\n' "$RUN_ID" >&2
  fi
  if [ "$rc" -ne 0 ] && [ "${ETAPA_G_KEEP_ON_FAILURE:-0}" = "1" ]; then
    printf 'Keeping resources for debugging: project=%s identity=%s network=%s\n' \
      "$ETAPA_G_PROJECT" "$IDENTITY_PROJECT" "$ETAPA_G_NETWORK" >&2
    exit "$rc"
  fi
  if [ "$OUR_COMPOSE_STARTED" = "1" ]; then
    dc down --volumes --remove-orphans --timeout 10 >/dev/null 2>&1
  fi
  if [ "$IDENTITY_STARTED" = "1" ]; then
    identity_dc down --volumes --remove-orphans --timeout 10 >/dev/null 2>&1
  fi
  if [ "$NETWORK_CREATED" = "1" ]; then
    docker network rm "$ETAPA_G_NETWORK" >/dev/null 2>&1
  fi
  if [ -n "$IDENTITY_SRC" ]; then
    rm -rf "$IDENTITY_SRC"
  fi
  exit "$rc"
}

identity_dc() {
  docker compose \
    --env-file "$IDENTITY_SRC/integration/compose.env" \
    -f "$IDENTITY_SRC/integration/compose.yaml" \
    -p "$IDENTITY_PROJECT" "$@"
}

dc() {
  docker compose \
    --env-file "$BASE/compose.env" \
    -f "$BASE/compose.yaml" \
    -p "$ETAPA_G_PROJECT" "$@"
}

trap cleanup EXIT

command -v docker >/dev/null || fail "docker not found"
command -v python3 >/dev/null || fail "python3 not found"
docker version >/dev/null || fail "Docker daemon unavailable"
docker compose version >/dev/null || fail "Docker Compose unavailable"

for image in postgres:17 python:3.12-slim; do
  docker image inspect "$image" >/dev/null 2>&1 \
    || fail "required local base image missing: $image (no automatic pull)"
done

RUN_ID="$(python3 -c 'import secrets; print(secrets.token_hex(16))')"
ETAPA_G_PROJECT="etapa-g-$RUN_ID"
ETAPA_G_NETWORK="etapa-g-$RUN_ID-net"
IDENTITY_PROJECT="identity-b6-$RUN_ID"
IDENTITY_RUN_ID="$RUN_ID"
IDENTITY_SRC="/tmp/etapa-g-identity-$RUN_ID"
IDENTITY_IMAGE="identity-b6:etapa-g"
IDENTITY_ADMIN_USER="identity_admin_$RUN_ID"
IDENTITY_DB="identity_b6_test_$RUN_ID"

ETAPA_G_SALES_IMAGE="ticketera-sales-service:etapa-g"
ETAPA_G_EVENT_IMAGE="ticketera-event-service:etapa-g"

ETAPA_G_ADMIN_PASSWORD="$(rand)"
ETAPA_G_EVENT_MIGRATOR_PASSWORD="$(rand)"
ETAPA_G_EVENT_APP_PASSWORD="$(rand)"
ETAPA_G_SALES_MIGRATOR_PASSWORD="$(rand)"
ETAPA_G_SALES_APP_PASSWORD="$(rand)"

ETAPA_G_OWNER_EMAIL="owner-$RUN_ID@example.test"
ETAPA_G_OWNER_PASSWORD="$(rand)"
ETAPA_G_CUSTOMER_EMAIL="customer-$RUN_ID@example.test"
ETAPA_G_CUSTOMER_PASSWORD="$(rand)"
ETAPA_G_OTHER_EMAIL="other-$RUN_ID@example.test"
ETAPA_G_OTHER_PASSWORD="$(rand)"

export DOCKER_BUILDKIT=0
export COMPOSE_DOCKER_CLI_BUILD=0
export ETAPA_G_PROJECT ETAPA_G_NETWORK ETAPA_G_RUN_ID ETAPA_G_SALES_IMAGE
export ETAPA_G_EVENT_IMAGE ETAPA_G_ADMIN_PASSWORD
export ETAPA_G_EVENT_MIGRATOR_PASSWORD ETAPA_G_EVENT_APP_PASSWORD
export ETAPA_G_SALES_MIGRATOR_PASSWORD ETAPA_G_SALES_APP_PASSWORD
export ETAPA_G_OWNER_EMAIL ETAPA_G_OWNER_PASSWORD
export ETAPA_G_CUSTOMER_EMAIL ETAPA_G_CUSTOMER_PASSWORD
export ETAPA_G_OTHER_EMAIL ETAPA_G_OTHER_PASSWORD
export IDENTITY_B6_PROJECT="$IDENTITY_PROJECT"
export IDENTITY_B6_RUN_ID="$IDENTITY_RUN_ID"
export IDENTITY_B6_IMAGE="$IDENTITY_IMAGE"
export IDENTITY_B6_POSTGRES_IMAGE="postgres:17"

printf 'Etapa G run id: %s\n' "$RUN_ID"

for filter in \
  "name=$ETAPA_G_PROJECT" \
  "name=$IDENTITY_PROJECT" \
  "name=$ETAPA_G_NETWORK"; do
  [ -z "$(docker ps -aq --filter "$filter")" ] \
    || fail "container name already exists for $filter"
  [ -z "$(docker network ls -q --filter "$filter")" ] \
    || fail "network already exists for $filter"
  [ -z "$(docker volume ls -q --filter "$filter")" ] \
    || fail "volume already exists for $filter"
done
if docker network inspect "$ETAPA_G_NETWORK" >/dev/null 2>&1; then
  fail "isolated network already exists: $ETAPA_G_NETWORK"
fi

printf 'Extracting Identity from %s\n' "$IDENTITY_BRANCH"
mkdir -p "$IDENTITY_SRC"
git -C "$REPO_ROOT" archive --format=tar "$IDENTITY_BRANCH" services/identity-service \
  | tar -x -C "$IDENTITY_SRC" --strip-components=2
[ -f "$IDENTITY_SRC/pyproject.toml" ] || fail "Identity source extraction failed"
[ -f "$IDENTITY_SRC/integration/compose.yaml" ] || fail "Identity B6 compose missing"

printf 'Building Identity image %s (legacy builder)\n' "$IDENTITY_IMAGE"
docker build --pull=false -t "$IDENTITY_IMAGE" \
  -f "$BASE/identity.Dockerfile" "$IDENTITY_SRC"

printf 'Starting Identity B6 project %s\n' "$IDENTITY_PROJECT"
IDENTITY_STARTED=1
identity_dc create --no-build --pull never
identity_dc up -d --no-recreate --no-build --pull never \
  --wait --wait-timeout 240 identity

IDENTITY_CONTAINER="$(identity_dc ps -q identity)"
[ -n "$IDENTITY_CONTAINER" ] || fail "Identity container not found"

printf 'Creating isolated network %s and attaching Identity\n' "$ETAPA_G_NETWORK"
docker network create --internal \
  --label "com.ticketera.etapa-g=$RUN_ID" "$ETAPA_G_NETWORK" >/dev/null
NETWORK_CREATED=1
docker network connect --alias identity "$ETAPA_G_NETWORK" "$IDENTITY_CONTAINER"

printf 'Issuing service token inside the Identity container\n'
ETAPA_G_SERVICE_TOKEN="$(
  identity_dc exec -T \
    -e IDENTITY_TOKEN_SUBJECT=etapa-g-service \
    -e IDENTITY_TOKEN_AUDIENCE=ticketera-internal \
    -e IDENTITY_TOKEN_ROLES=SERVICE \
    identity python - <"$BASE/issue_service_tokens.py"
)"
case "$ETAPA_G_SERVICE_TOKEN" in
  *.*.*) ;;
  *) fail "service token issuance returned an invalid value" ;;
esac
export ETAPA_G_SERVICE_TOKEN

printf 'Building Event and Sales images\n'
dc build

printf 'Starting disposable PostgreSQL\n'
OUR_COMPOSE_STARTED=1
dc up -d --no-build --pull never --wait --wait-timeout 120 postgres-etapa-g

printf 'Bootstrapping databases and roles\n'
dc run --rm --no-deps db-bootstrap

printf 'Running Event migrations with event_migrator\n'
dc run --rm --no-deps event-service-migrate

printf 'Running Sales migrations with sales_migrator\n'
dc run --rm --no-deps sales-service-migrate

printf 'Granting runtime privileges\n'
dc run --rm --no-deps db-grants

printf 'Registering real Identity users\n'
USERS_JSON="$(dc run --rm -T --no-deps prepare-users)"
OWNER_ID="$(printf '%s' "$USERS_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["owner"]["id"])')"
OTHER_ID="$(printf '%s' "$USERS_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["other"]["id"])')"
[ -n "$OWNER_ID" ] && [ -n "$OTHER_ID" ] || fail "user registration output incomplete"

IDENTITY_PG="$(identity_dc ps -q postgres-integration)"
[ -n "$IDENTITY_PG" ] || fail "Identity PostgreSQL container not found"

assign_role() {
  local user_id="$1"
  local role="$2"
  docker exec -i "$IDENTITY_PG" sh -c '
    export PGPASSWORD="$(cat /run/identity-admin/password)"
    exec psql -h 127.0.0.1 -U "$1" -d "$2" -v ON_ERROR_STOP=1 \
      -v user_id="$3" -v role="$4"
  ' sh "$IDENTITY_ADMIN_USER" "$IDENTITY_DB" "$user_id" "$role" \
    <"$BASE/scripts/assign_role.sql"
}

printf 'Assigning EVENT_OWNER through documented Identity SQL\n'
assign_role "$OWNER_ID" EVENT_OWNER
assign_role "$OTHER_ID" EVENT_OWNER

printf 'Starting Event and Sales APIs\n'
dc up -d --no-build --pull never --wait --wait-timeout 180 \
  event-service-api sales-service-api

printf 'Running end-to-end smoke\n'
dc run --rm -T --no-deps smoke

printf 'Etapa G smoke completed successfully\n'
