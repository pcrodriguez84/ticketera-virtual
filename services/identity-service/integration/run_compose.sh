#!/usr/bin/env bash
# Invoke from services/identity-service, in a terminal with Docker + Python 3.
set -euo pipefail
command -v docker >/dev/null
command -v python3 >/dev/null
python3 integration/check_compose.py preflight
compose=(docker compose --env-file integration/compose.env -f integration/compose.yaml -p "$IDENTITY_B6_PROJECT")
cleanup() {
  status=$?
  trap - EXIT INT TERM
  if ! "${compose[@]}" down --volumes --timeout 10; then
    status=1
  fi
  for kind in container network volume; do
    if [[ "$kind" == container ]]; then
      remaining=$(docker container ls -aq --filter "label=com.docker.compose.project=$IDENTITY_B6_PROJECT") || status=1
    else
      remaining=$(docker "$kind" ls -q --filter "label=com.docker.compose.project=$IDENTITY_B6_PROJECT") || status=1
    fi
    if [[ -n "${remaining:-}" ]]; then status=1; fi
  done
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
"${compose[@]}" create --no-build --pull never
python3 integration/check_compose.py inspect
"${compose[@]}" up -d --no-recreate --no-build --pull never --wait --wait-timeout 180 identity
# Start only the pre-created tests container; dependencies are already healthy.
"${compose[@]}" up --no-deps --no-recreate --no-build --pull never --abort-on-container-exit --exit-code-from tests tests
