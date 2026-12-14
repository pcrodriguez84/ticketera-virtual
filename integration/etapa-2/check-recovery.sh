#!/usr/bin/env bash
# Read-only after a host reboot. Inspect mount types and ownership, never Config.Env.
set -eu
project=${1:-}
[[ $project =~ ^etapa2-[0-9a-f]{32}$ ]] || exit 2
pg="$project-postgres-integration-1"
shape=$(docker container inspect --format '{{index .Config.Labels "com.docker.compose.project"}} {{index .Config.Labels "com.docker.compose.service"}} {{.State.Status}} {{if index .HostConfig.Tmpfs "/var/lib/postgresql/data"}}tmpfs{{else}}unknown{{end}}' "$pg")
if [[ $shape != "$project postgres-integration exited tmpfs" ]]; then
    printf 'INDETERMINADO: estado, titular o montaje PGDATA distinto del esperado. Conservar el entorno detenido para revisión.\n'
    exit 2
fi
for name in admin application keys testing; do
    shape=$(docker volume inspect --format '{{index .Labels "com.docker.compose.project"}} {{index .Labels "com.docker.compose.volume"}} {{.Driver}} {{index .Options "type"}}' "${project}_$name")
    if [[ $shape != "$project $name local tmpfs" ]]; then
        printf 'INDETERMINADO: volumen de Identity no coincide con el diseño. Requiere revisión.\n'
        exit 2
    fi
done
printf 'BLOQUEADO: PGDATA y los cuatro volúmenes de Identity eran tmpfs. Tras el apagado se necesita un respaldo anterior de datos y secretos. No iniciar el proyecto.\n'
exit 3
