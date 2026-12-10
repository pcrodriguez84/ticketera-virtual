#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
dir=/dev/shm/ticketera-etapa1-$(id -u)
action=${1:-help}
if [[ $action == prepare ]]; then
  web_port=${WEB_PORT:-8081}
  [[ $web_port =~ ^[1-9][0-9]{0,4}$ ]] && ((web_port <= 65535)) || { printf 'WEB_PORT must be an integer between 1 and 65535.\n' >&2; exit 1; }
  mkdir -m 700 "$dir" || { printf 'Active run exists; inspect or clean it first.\n' >&2; exit 1; }
  python3 - "$dir/run.env" "$web_port" <<'PY'
import secrets, sys
with open(sys.argv[1], 'x') as f:
    print('IDENTITY_B6_RUN_ID=' + secrets.token_hex(16), file=f)
    for key in 'EVENT_APP EVENT_MIGRATOR SALES_APP SALES_MIGRATOR EVENT_SECRET SALES_SECRET BROKER_PASSWORD SALES_BROKER_PASSWORD'.split():
        print(key + '=' + secrets.token_hex(32), file=f)
    print('WEB_PORT=' + sys.argv[2], file=f)
PY
  printf 'Ephemeral configuration ready (WEB_PORT=%s).\n' "$web_port"; exit
fi
[[ -d $dir && -O $dir && ! -L $dir ]] || { printf 'Run prepare first.\n' >&2; exit 1; }
set -a
source "$dir/run.env"
set +a
# Runs created before WEB_PORT was persisted keep the documented default.
export WEB_PORT=${WEB_PORT:-8081}
[[ $WEB_PORT =~ ^[1-9][0-9]{0,4}$ ]] && ((WEB_PORT <= 65535)) || { printf 'Invalid WEB_PORT in run configuration.\n' >&2; exit 1; }
if [[ ($action == logs || $action == down) && -z ${SALES_BROKER_PASSWORD:-} ]]; then
  # Block A run.env files predate this variable. Compose still interpolates it
  # for diagnostics/cleanup, but these actions never open an AMQP connection.
  SALES_BROKER_PASSWORD=$(python3 -c 'import secrets; print(secrets.token_hex(32))')
  export SALES_BROKER_PASSWORD
fi
[[ $IDENTITY_B6_RUN_ID =~ ^[0-9a-f]{32}$ ]]
project=etapa1-$IDENTITY_B6_RUN_ID
export IDENTITY_B6_IMAGE=etapa1-identity:$IDENTITY_B6_RUN_ID IDENTITY_B6_POSTGRES_IMAGE=postgres:17 IDENTITY_B6_PROJECT=$project
unset COMPOSE_PROFILES COMPOSE_COMPATIBILITY
dc=(docker compose --env-file "$dir/run.env" -f compose.integration.yaml -p "$project")
case $action in
  validate) "${dc[@]}" --profile smoke config -q ;;
  up)
    [[ ! -e $dir/owned ]] || { printf 'Use a fresh run after down.\n' >&2; exit 1; }
    for kind in container network volume; do
      flags=(-q); [[ $kind != container ]] || flags+=(-a)
      found=$(docker "$kind" ls "${flags[@]}" --filter "name=$project")
      [[ -z $found ]] || { printf 'Resource collision.\n' >&2; exit 1; }
    done
    touch "$dir/owned"
    "${dc[@]}" --profile smoke config -q
    "${dc[@]}" build identity event-service sales-service web
    "${dc[@]}" pull --policy missing postgres-integration rabbitmq
    "${dc[@]}" create --no-build --pull never
    python3 integration/etapa-1/inspect_run.py
    "${dc[@]}" up -d --no-build --pull never --no-recreate --wait --wait-timeout 240 outbox expiration sales-consumer web
    ;;
  organizer)
    [[ -e $dir/owned && -n ${ETAPA_G_OWNER_EMAIL:-} ]] || { printf 'Start the demo and set ETAPA_G_OWNER_EMAIL.\n' >&2; exit 1; }
    "${dc[@]}" run --rm --no-deps -e ETAPA_G_OWNER_EMAIL organizer
    printf 'Organizer role assigned. Log in again to obtain a new JWT.\n'
    ;;
  smoke)
    [[ -e $dir/owned ]]
    for worker in expiration outbox sales-consumer; do
      running=$("${dc[@]}" ps --status running --services "$worker"); [[ $running == "$worker" ]]
    done
    consumer_health=$("${dc[@]}" ps --all --format '{{.Health}}' sales-consumer)
    [[ $consumer_health == healthy ]] || { printf 'Sales consumer is not healthy.\n' >&2; exit 1; }
    sample=$(openssl rand -hex 12)
    export ETAPA_G_OWNER_EMAIL="owner-$sample@example.com" ETAPA_G_CUSTOMER_EMAIL="customer-$sample@example.com"
    ETAPA_G_OWNER_PASSWORD=$(openssl rand -hex 24); export ETAPA_G_OWNER_PASSWORD
    ETAPA_G_CUSTOMER_PASSWORD=$(openssl rand -hex 24); export ETAPA_G_CUSTOMER_PASSWORD
    export ETAPA_G_IDENTITY_BASE_URL=http://identity:8001
    users=(-e ETAPA_G_OWNER_EMAIL -e ETAPA_G_CUSTOMER_EMAIL -e ETAPA_G_OWNER_PASSWORD -e ETAPA_G_CUSTOMER_PASSWORD -e ETAPA_G_IDENTITY_BASE_URL)
    "${dc[@]}" run --rm --no-deps "${users[@]}" smoke python /jobs/smoke.py register
    "${dc[@]}" run --rm --no-deps -e ETAPA_G_OWNER_EMAIL organizer
    baseline=$("${dc[@]}" run -T --rm --no-deps topology python /jobs/topology.py count)
    [[ $baseline =~ ^[0-9]+$ ]]
    "${dc[@]}" run --rm --no-deps "${users[@]}" smoke
    "${dc[@]}" run -T --rm --no-deps topology python /jobs/topology.py "$baseline" >/dev/null
    printf 'PASS outbox routed to etapa1.probe\n'
    ;;
  logs)
    "${dc[@]}" ps -a --format 'table {{.Service}}\t{{.State}}\t{{.Health}}\t{{.ExitCode}}'
    # Allowlist diagnostic categories only; never print the original line.
    "${dc[@]}" logs --no-color --tail 80 | python3 -c '
import re, sys
for line in sys.stdin:
    service, _, body = line.partition("|")
    guard = re.fullmatch(r"\s*B6 migration guard=([a-z_]+)\s*", body)
    if re.fullmatch(r"(?:etapa1-[0-9a-f]{32}-)?setup-1", service.strip()) and guard:
        print("setup-1 guard=" + guard[1]); continue
    m = re.search(r"\b(InsufficientPrivilege|OperationalError|UndefinedTable|IntegrityError|ValidationError|PermissionError|AMQPConnectionError|expiration_batch_failed|event_consumer_connection_failed|event_message_rejected|ERROR|FATAL|failed|Alembic (?:upgrade|check|current))\b", body)
    if m and re.fullmatch(r"[\w-]+\s*", service): print(service.strip(), m[0])'
    ;;
  down)
    if [[ -e $dir/owned ]]; then
      "${dc[@]}" --profile smoke down --volumes
      for domain in identity event sales web; do
        ref=etapa1-$domain:$IDENTITY_B6_RUN_ID
        if docker image inspect "$ref" >/dev/null 2>&1; then docker image rm "$ref"; fi
      done
    fi
    rm -f "$dir/owned" "$dir/run.env"; rmdir "$dir"
    ;;
  *) printf 'Usage: bash integration/etapa-1/run.sh {prepare|validate|up|organizer|smoke|logs|down}\n' >&2; exit 2 ;;
esac
