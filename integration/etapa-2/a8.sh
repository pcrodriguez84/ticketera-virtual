# Sourced by run.sh with the active project and private env already selected.
set +x
unset GEMINI_API_KEY
[[ $(stat -c %a "$dir") == 700 ]]
web_binding=$(docker container inspect --format '{{with index .HostConfig.PortBindings "80/tcp"}}{{range .}}{{.HostIp}}:{{.HostPort}}{{end}}{{end}}' "$project-web-1")
[[ $web_binding == "127.0.0.1:$WEB_PORT" ]]
exec 9<"$dir"
flock -n 9 || { printf 'Hay otra operación activa.\n' >&2; exit 1; }
export ASSISTANT_IMAGE_REPO=etapa2-assistant-a8
export A8_SECRET_FILE="$dir/gemini.secret"
real=("${dc[@]}" -f compose.etapa2.gemini.yaml)
case $action in
  a8-build)
    "${dc[@]}" config -q
    A8_SECRET_FILE=/dev/null "${real[@]}" config -q
    base="etapa2-assistant:$IDENTITY_B6_RUN_ID"
    docker image inspect --format '{{.Id}}' "$base" >/dev/null
    docker build --network=none --build-arg "BASE_IMAGE=$base" -t "$ASSISTANT_IMAGE_REPO:$IDENTITY_B6_RUN_ID" -f services/assistant-service/Dockerfile.a8 services/assistant-service
    "${dc[@]}" build web
    ;;
  a8-enable|a8-disable)
    if [[ $action == a8-enable ]]; then
      # Archivo atómico en tmpfs, directorio 0700. Compose local monta por bind:
      # el UID no privilegiado 65534 del contenedor necesita poder leer el inode.
      python3 integration/etapa-2/mount_key.py "$A8_SECRET_FILE"
      dc=("${real[@]}")
    fi
    "${dc[@]}" config -q
    "${dc[@]}" up -d --no-deps --no-build --pull never --force-recreate --wait --wait-timeout 240 assistant-service
    # Nginx resuelve assistant-service al iniciar; refrescar la IP tras recrearlo.
    "${dc[@]}" up -d --no-deps --no-build --pull never --force-recreate --wait web
    if [[ $action == a8-disable ]]; then rm -f "$A8_SECRET_FILE"; fi
    ;;
  a8-compare)
    [[ ${2:-} == gemini || ${2:-} == disabled ]]
    python3 integration/etapa-2/compare_a8.py "$2" "$("${dc[@]}" ps -q assistant-service)"
    ;;
esac
