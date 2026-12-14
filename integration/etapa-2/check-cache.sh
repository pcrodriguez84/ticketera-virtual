# Sourced by run.sh i4-cache: verifica caché caliente, caída y recuperación.
[[ $("${dc[@]}" ps --format '{{.Health}}' catalog-redis) == healthy ]]
page() {
  curl --noproxy '*' -fsS --max-time 8 \
    "http://127.0.0.1:$WEB_PORT/api/event/v1/events?page=1&pageSize=37" | sha256sum
}
redis() { "${dc[@]}" exec -T catalog-redis redis-cli --raw "$@"; }
hits() { redis INFO stats | tr -d '\r' | awk -F: '$1=="keyspace_hits" {print $2}'; }
cached() {
  local gen ttl before after
  gen=$(redis GET catalog:v1:generation)
  [[ -n $gen ]] || return 1
  ttl=$(redis TTL "catalog:v1:$gen:1:37")
  (( ttl > 0 )) || return 1
  before=$(hits)
  [[ $(page) == "$baseline" ]] || return 1
  after=$(hits)
  (( after - before >= 2 )) || return 1
  printf 'Redis: TTL=%ss, hits +%s\n' "$ttl" "$((after-before))"
}
stopped=0
restore() {
  [[ $stopped == 1 ]] || return 0
  "${dc[@]}" start catalog-redis >/dev/null || return 1
  for _ in $(seq 30); do
    if [[ $("${dc[@]}" ps --format '{{.Health}}' catalog-redis) == healthy ]]; then
      stopped=0
      return 0
    fi
    sleep 1
  done
  return 1
}
on_exit() {
  local status=$?
  trap - EXIT INT TERM HUP
  if ! restore; then
    printf 'FAIL Redis no se recuperó; ejecutar: bash integration/etapa-2/run.sh i4-redis-start\n' >&2
    [[ $status == 0 ]] && status=1
  fi
  exit "$status"
}
trap on_exit EXIT
trap 'exit 130' INT TERM HUP

baseline=$(page)
cached
printf 'PASS catálogo caliente con caché (%s)\n' "$baseline"
"${dc[@]}" stop catalog-redis
stopped=1
[[ -z $("${dc[@]}" ps --status running --services catalog-redis) ]]
[[ $(page) == "$baseline" ]] || { printf 'FAIL fallback cambió el cuerpo\n' >&2; exit 1; }
printf 'PASS fallback idéntico con Redis detenido\n'
restore || { printf 'FAIL Redis no volvió\n' >&2; exit 1; }
[[ $(page) == "$baseline" ]]
cached
printf 'PASS Redis recuperado y sirviendo caché (%s)\n' "$baseline"
