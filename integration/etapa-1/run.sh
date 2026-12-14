#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
stage=etapa1
if [[ ${1:-} == --etapa2 ]]; then stage=etapa2; shift; fi
dir=/dev/shm/ticketera-$stage-$(id -u)
action=${1:-help}
if [[ $stage == etapa2 && $action == persist-resume && ! -e $dir/run.env ]]; then
  [[ ${ETAPA2_RUN_ID:-} =~ ^[0-9a-f]{32}$ ]] || { printf 'Define ETAPA2_RUN_ID con el ID del run persistente.\n' >&2; exit 1; }
  python3 integration/etapa-1/config-vault.py restore etapa2 "$ETAPA2_RUN_ID"
fi
if [[ $action == prepare ]]; then
  web_port=${WEB_PORT:-8081}
  [[ $web_port =~ ^[1-9][0-9]{0,4}$ ]] && ((web_port <= 65535)) || { printf 'WEB_PORT must be an integer between 1 and 65535.\n' >&2; exit 1; }
  mkdir -m 700 "$dir" || { printf 'Active run exists; inspect or clean it first.\n' >&2; exit 1; }
  python3 - "$dir/run.env" "$web_port" "$stage" <<'PY'
import secrets, sys
with open(sys.argv[1], 'x') as f:
    print('IDENTITY_B6_RUN_ID=' + secrets.token_hex(16), file=f)
    for key in 'EVENT_APP EVENT_MIGRATOR SALES_APP SALES_MIGRATOR EVENT_SECRET SALES_SECRET BROKER_PASSWORD SALES_BROKER_PASSWORD'.split():
        print(key + '=' + secrets.token_hex(32), file=f)
    print('WEB_PORT=' + sys.argv[2], file=f)
    if sys.argv[3] == 'etapa2':
        for key in ('ASSISTANT_RUNTIME', 'ASSISTANT_MIGRATOR'):
            print(key + '=' + secrets.token_hex(32), file=f)
PY
  run_id=$(python3 - "$dir/run.env" <<'PY'
import sys
with open(sys.argv[1]) as handle:
    print(next(row.split('=', 1)[1].strip() for row in handle if row.startswith('IDENTITY_B6_RUN_ID=')))
PY
)
  python3 integration/etapa-1/config-vault.py backup "$stage" "$run_id" || printf 'Aviso: no se guardó el respaldo de configuración; recover no estará disponible tras un reinicio.\n' >&2
  printf 'Ephemeral configuration ready (WEB_PORT=%s).\n' "$web_port"; exit
fi
[[ -d $dir && -O $dir && ! -L $dir ]] || { printf 'Run prepare first. If this is a persistent Etapa II run after a reboot, use ETAPA2_RUN_ID=<id> ./integration/etapa-1/run.sh --etapa2 persist-resume.\n' >&2; exit 1; }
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
project=$stage-$IDENTITY_B6_RUN_ID
export IDENTITY_B6_IMAGE=etapa1-identity:$IDENTITY_B6_RUN_ID IDENTITY_B6_POSTGRES_IMAGE=postgres:17 IDENTITY_B6_PROJECT=$project
unset COMPOSE_PROFILES COMPOSE_COMPATIBILITY
dc=(docker compose --env-file "$dir/run.env" -f compose.integration.yaml -p "$project")
if [[ $stage == etapa2 ]]; then
  export IDENTITY_B6_POSTGRES_IMAGE=pgvector/pgvector:0.8.1-pg17
  dc+=(-f compose.etapa2.yaml)
fi
persist=0
if [[ $stage == etapa2 ]] && { [[ -e $dir/persist ]] || docker volume inspect "${project}_pgdata" >/dev/null 2>&1; }; then
  persist=1
  dc+=(-f compose.etapa2.persist.yaml)
  export IDENTITY_B6_PGDATA_TMPFS=/b6-pgdata-tmpfs RABBITMQ_TMPFS=/b6-rabbitmq-tmpfs
fi
case $action in
  a8-build|a8-enable|a8-disable|a8-compare)
    [[ $stage == etapa2 && -e $dir/owned && $WEB_PORT == 8082 ]]
    source integration/etapa-2/a8.sh
    ;;
  persist-images)
    [[ $stage == etapa2 && ! -e $dir/owned ]]
    source integration/etapa-2/persist.sh
    persist_main images
    ;;
  persist-save|persist-stop|persist-resume|persist-check|persist-test)
    [[ $stage == etapa2 && -e $dir/owned && $persist == 1 ]]
    source integration/etapa-2/persist.sh
    persist_main "${action#persist-}"
    ;;
  validate) "${dc[@]}" --profile smoke config -q ;;
  build)
    [[ $stage == etapa2 && ! -e $dir/owned ]]
    "${dc[@]}" --profile smoke config -q
    "${dc[@]}" build identity event-service sales-service assistant-service web
    "${dc[@]}" pull --policy missing postgres-integration grants rabbitmq catalog-redis
    ;;
  up)
    [[ ! -e $dir/owned ]] || { printf 'Use a fresh run after down.\n' >&2; exit 1; }
    for kind in container network volume; do
      flags=(-q); [[ $kind != container ]] || flags+=(-a)
      found=$(docker "$kind" ls "${flags[@]}" --filter "name=$project")
      [[ -z $found ]] || { printf 'Resource collision.\n' >&2; exit 1; }
    done
    "${dc[@]}" --profile smoke config -q
    if [[ $stage == etapa1 ]]; then
      "${dc[@]}" build identity event-service sales-service web
      "${dc[@]}" pull --policy missing postgres-integration rabbitmq
    fi
    touch "$dir/owned"
    python3 integration/etapa-1/config-vault.py backup "$stage" "$IDENTITY_B6_RUN_ID" || printf 'Aviso: no se guardó el respaldo de configuración; recover no estará disponible tras un reinicio.\n' >&2
    "${dc[@]}" create --no-build --pull never
    if ((persist)); then
      python3 integration/etapa-2/inspect_persist.py created "$project" "$WEB_PORT"
    else
      python3 integration/etapa-1/inspect_run.py "$stage"
    fi
    if ((persist)); then
      "${dc[@]}" up -d --no-build --pull never --no-recreate --wait --wait-timeout 240 prepare
      source integration/etapa-2/persist.sh
      persist_save_seed
    fi
    if [[ $stage == etapa2 ]]; then
      "${dc[@]}" up -d --no-build --pull never --no-recreate catalog-redis
    fi
    "${dc[@]}" up -d --no-build --pull never --no-recreate --wait --wait-timeout 240 outbox expiration sales-consumer web
    if ((persist)); then
      persist_check
    fi
    ;;
  organizer)
    [[ -e $dir/owned && -n ${ETAPA_G_OWNER_EMAIL:-} ]] || { printf 'Start the demo and set ETAPA_G_OWNER_EMAIL.\n' >&2; exit 1; }
    "${dc[@]}" run -T --rm --no-deps -e ETAPA_G_OWNER_EMAIL organizer
    printf 'Organizer role assigned. Log in again to obtain a new JWT.\n'
    ;;
  i4-redis-start)
    [[ $stage == etapa2 && -e $dir/owned ]]
    "${dc[@]}" start catalog-redis
    for _ in $(seq 30); do
      [[ $("${dc[@]}" ps --format '{{.Health}}' catalog-redis) != healthy ]] || { printf 'Redis healthy.\n'; exit 0; }
      sleep 1
    done
    printf 'Redis did not become healthy.\n' >&2; exit 1
    ;;
  demo|i4|i4-cache)
    [[ $stage == etapa2 && -e $dir/owned ]]
    [[ $("${dc[@]}" port web 80) == "127.0.0.1:$WEB_PORT" ]]
    [[ $("${dc[@]}" ps --status running --services web) == web ]]
    exec 9<"$dir"
    flock -n 9 || { printf 'Another I4 probe is running.\n' >&2; exit 1; }
    if [[ $action == i4-cache ]]; then
      source integration/etapa-2/check-cache.sh
    else
      I4_ASSISTANT=$("${dc[@]}" ps -q assistant-service)
      [[ -n $I4_ASSISTANT ]]
      export I4_ASSISTANT
      python3 integration/etapa-2/i4.py "$action" "$dir"
    fi
    ;;
  check)
    [[ $stage == etapa2 && -e $dir/owned ]]
    "${dc[@]}" exec -T web nginx -t
    for service in assistant-service postgres-integration catalog-redis; do
      [[ $("${dc[@]}" ps --format '{{.Health}}' "$service") == healthy ]] || { printf '%s not healthy.\n' "$service"; exit 1; }
    done
    [[ $("${dc[@]}" ps --all --format '{{.ExitCode}}' assistant-migrate) == 0 ]]
    base="http://127.0.0.1:$WEB_PORT/api/assistant"
    code=$(curl -sS --max-time 5 -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' -d '{"query":"música"}' "$base/v1/assistant/recommendations")
    [[ $code == 401 ]]
    code=$(curl -sS --max-time 5 -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' -d '{"message":"jazz"}' "$base/v1/assistant/chat")
    [[ $code == 401 ]]
    for path in /internal/ /docs; do
      [[ $(curl -sS --max-time 5 -o /dev/null -w '%{http_code}' -X POST "$base$path") == 404 ]]
    done
    printf 'PASS nginx, migration, health and Assistant route boundaries\n'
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
    if re.fullmatch(r"(?:etapa[12]-[0-9a-f]{32}-)?setup-1", service.strip()) and guard:
        print("setup-1 guard=" + guard[1]); continue
    m = re.search(r"\b(InsufficientPrivilege|OperationalError|UndefinedTable|IntegrityError|ValidationError|PermissionError|AMQPConnectionError|expiration_batch_failed|event_consumer_connection_failed|event_message_rejected|ERROR|FATAL|failed|Alembic (?:upgrade|check|current))\b", body)
    if m and re.fullmatch(r"[\w-]+\s*", service): print(service.strip(), m[0])'
    ;;
  down)
    if ((persist)); then
      [[ ${ETAPA2_PERSIST_DISCARD:-0} == 1 ]] || { printf 'Entorno persistente: usar persist-stop. Para descartar datos, definir ETAPA2_PERSIST_DISCARD=1.\n' >&2; exit 1; }
    fi
    if [[ -e $dir/owned ]]; then
      "${dc[@]}" --profile smoke down --volumes
      for domain in identity event sales web; do
        ref=etapa1-$domain:$IDENTITY_B6_RUN_ID
        if docker image inspect "$ref" >/dev/null 2>&1; then docker image rm "$ref"; fi
      done
      if [[ $stage == etapa2 ]]; then
        for ref in "etapa2-assistant:$IDENTITY_B6_RUN_ID" "etapa2-assistant-a8:$IDENTITY_B6_RUN_ID"; do
          if docker image inspect "$ref" >/dev/null 2>&1; then docker image rm "$ref"; fi
        done
      fi
    fi
    if [[ $stage == etapa2 ]]; then rm -f "$dir/i4-owner.secret" "$dir/i4-events.json" "$dir/gemini.secret"; fi
    rm -f "$dir/owned" "$dir/run.env" "$dir/persist" "$dir/persist-before.json" "$dir/persist-after.json"; rmdir "$dir"
    python3 integration/etapa-1/config-vault.py forget "$stage" "$IDENTITY_B6_RUN_ID" || printf 'Aviso: no se pudo olvidar el respaldo de configuración.\n' >&2
    ;;
  *) printf 'Actions: prepare, validate, up, organizer, smoke, logs, down; Etapa II also requires build before up, supports check, demo, i4, i4-cache, i4-redis-start, and persistence via persist-images, persist-save, persist-stop, persist-resume, persist-check, persist-test.\n' >&2; exit 2 ;;
esac
