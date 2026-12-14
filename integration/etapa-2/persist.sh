#!/usr/bin/env bash
# Acciones A8.2. Se cargan desde run.sh con dc, dir, project y WEB_PORT definidos.
set -eu

persist_save_seed() {
  [[ $("${dc[@]}" ps --status running --services prepare) == prepare ]] || {
    printf 'prepare debe estar en ejecución para respaldar el material de Identity.\n' >&2
    return 1
  }
  docker run --rm --network none --user 0:0 --read-only \
    --tmpfs /tmp:rw,noexec,nosuid,nodev \
    --entrypoint sh \
    -v "${project}_admin:/src/admin:ro" \
    -v "${project}_application:/src/application:ro" \
    -v "${project}_testing:/src/testing:ro" \
    -v "${project}_keys:/src/keys:ro" \
    -v "${project}_identity_seed:/seed" \
    "$IDENTITY_B6_IMAGE" -c '
      set -eu
      [ -f /src/keys/.prepared ]
      for name in admin application testing keys; do
        rm -rf "/seed/$name"
        mkdir -p "/seed/$name"
        cp -a "/src/$name/." "/seed/$name/"
      done
      chown -R 10001:10001 /seed
    '
  printf 'Identity respaldado en %s_identity_seed.\n' "$project"
}

persist_images() {
  [[ ${ETAPA2_REUSE_RUN_ID:-} =~ ^[0-9a-f]{32}$ ]] || {
    printf 'Definir ETAPA2_REUSE_RUN_ID con el ID de las imágenes existentes.\n' >&2
    return 1
  }
  "${dc[@]}" --profile smoke config -q
  IDENTITY_B6_PGDATA_TMPFS=/b6-pgdata-tmpfs RABBITMQ_TMPFS=/b6-rabbitmq-tmpfs \
    "${dc[@]}" -f compose.etapa2.persist.yaml --profile smoke config -q
  for name in identity event sales; do
    docker image inspect "etapa1-$name:$ETAPA2_REUSE_RUN_ID" >/dev/null
  done
  docker image inspect "etapa2-assistant:$ETAPA2_REUSE_RUN_ID" >/dev/null
  for name in identity event sales; do
    docker tag "etapa1-$name:$ETAPA2_REUSE_RUN_ID" "etapa1-$name:$IDENTITY_B6_RUN_ID"
  done
  docker tag "etapa2-assistant:$ETAPA2_REUSE_RUN_ID" "etapa2-assistant:$IDENTITY_B6_RUN_ID"
  base="etapa2-assistant:$IDENTITY_B6_RUN_ID"
  docker build --network=none --build-arg "BASE_IMAGE=$base" \
    -t "$base" -t "etapa2-assistant-a8:$IDENTITY_B6_RUN_ID" \
    -f services/assistant-service/Dockerfile.a8 services/assistant-service
  "${dc[@]}" build web
  "${dc[@]}" pull --policy missing postgres-integration grants rabbitmq catalog-redis
  touch "$dir/persist"
  python3 integration/etapa-1/config-vault.py backup etapa2 "$IDENTITY_B6_RUN_ID" || printf 'Aviso: no se pudo registrar la intención persistente en el vault.\n' >&2
  printf 'Imágenes reutilizadas y capa A8 construida sobre la base local.\n'
}

persist_stop() {
  persist_save_seed
  "${dc[@]}" stop --timeout 30
  printf 'Entorno detenido. Volúmenes pgdata, rabbitmq_data e identity_seed conservados.\n'
}

persist_seed_ready() {
  docker run --rm --network none --user 0:0 --read-only \
    --tmpfs /tmp:rw,noexec,nosuid,nodev --entrypoint sh \
    -v "${project}_identity_seed:/seed:ro" \
    "$IDENTITY_B6_IMAGE" -c '[ -f /seed/keys/.prepared ]' || {
    printf 'identity_seed no contiene el material preparado; no se reanuda para no regenerar credenciales.\n' >&2
    return 1
  }
}

persist_start() {
  for name in pgdata rabbitmq_data identity_seed; do
    docker volume inspect "${project}_$name" >/dev/null 2>&1 || {
      printf 'Falta el volumen %s_%s; no se reanuda una corrida incompleta.\n' "$project" "$name" >&2
      return 1
    }
  done
  persist_seed_ready
  "${dc[@]}" up -d --no-deps --no-build --pull never --force-recreate --wait --wait-timeout 240 prepare
  "${dc[@]}" up -d --no-deps --no-build --pull never --no-recreate --wait --wait-timeout 240 postgres-integration
  "${dc[@]}" up -d --no-deps --no-build --pull never --no-recreate --wait --wait-timeout 240 rabbitmq
  "${dc[@]}" up -d --no-deps --no-build --pull never --no-recreate --wait --wait-timeout 120 catalog-redis
  "${dc[@]}" up -d --no-deps --no-build --pull never --no-recreate --wait --wait-timeout 240 identity
  "${dc[@]}" up -d --no-deps --no-build --pull never --no-recreate --wait --wait-timeout 240 event-service sales-service
  if [[ -e $dir/gemini.secret ]]; then
    A8_SECRET_FILE="$dir/gemini.secret" ASSISTANT_IMAGE_REPO=etapa2-assistant-a8 \
      "${dc[@]}" -f compose.etapa2.gemini.yaml \
      up -d --no-deps --no-build --pull never --no-recreate --wait --wait-timeout 240 assistant-service
  else
    "${dc[@]}" up -d --no-deps --no-build --pull never --force-recreate --wait --wait-timeout 240 assistant-service
  fi
  "${dc[@]}" up -d --no-deps --no-build --pull never --no-recreate --wait --wait-timeout 240 web outbox expiration sales-consumer
  printf 'Entorno reanudado sin prepare ni regeneración de credenciales.\n'
}

persist_check() {
  python3 integration/etapa-2/inspect_persist.py running "$project" "$WEB_PORT"
  for service in postgres-integration rabbitmq identity event-service sales-service assistant-service catalog-redis sales-consumer; do
    [[ $("${dc[@]}" ps --format '{{.Health}}' "$service") == healthy ]] || {
      printf '%s no está healthy.\n' "$service" >&2
      return 1
    }
  done
  for service in prepare web outbox expiration; do
    [[ $("${dc[@]}" ps --status running --services "$service") == "$service" ]] || {
      printf '%s no está en ejecución.\n' "$service" >&2
      return 1
    }
  done
  printf 'PASS persistent environment: montajes, volúmenes, aislamiento y health.\n'
}

persist_test() {
  persist_check
  python3 integration/etapa-2/persist_probe.py create \
    --project "$project" --env-file "$dir/run.env" \
    --run-id "$IDENTITY_B6_RUN_ID" --persist
  before="$dir/persist-before.json"
  after="$dir/persist-after.json"
  python3 integration/etapa-2/persist_probe.py snapshot \
    --project "$project" --env-file "$dir/run.env" \
    --run-id "$IDENTITY_B6_RUN_ID" --persist > "$before"
  persist_stop
  persist_start
  persist_check
  python3 integration/etapa-2/persist_probe.py snapshot \
    --project "$project" --env-file "$dir/run.env" \
    --run-id "$IDENTITY_B6_RUN_ID" --persist > "$after"
  python3 integration/etapa-2/persist_probe.py verify "$before" "$after"
  rm -f "$before" "$after"
  printf 'PASS persistencia: PostgreSQL, Identity, RabbitMQ y embeddings sobrevivieron stop/resume.\n'
}

persist_main() {
  case $1 in
    images) persist_images ;;
    save) persist_save_seed ;;
    stop) persist_stop ;;
    resume) persist_start; persist_check ;;
    check) persist_check ;;
    test) persist_test ;;
    *) printf 'Acción persistente desconocida: %s\n' "$1" >&2; return 2 ;;
  esac
}
