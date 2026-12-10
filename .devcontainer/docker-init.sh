#!/usr/bin/env bash
set -euo pipefail

HOST_SOCKET=/var/run/docker-host.sock
TARGET_SOCKET=/var/run/docker.sock
DEV_USER=vscode

if [ "$(id -u)" -ne 0 ]; then
    exec "$@"
fi

if [ ! -S "$HOST_SOCKET" ]; then
    echo "[docker-init] WARNING: $HOST_SOCKET is not available; Docker CLI will not reach the host engine." >&2
    exec gosu "$DEV_USER" "$@"
fi

setup_group_access() {
    local socket_gid group_name

    socket_gid="$(stat -c '%g' "$HOST_SOCKET")" || return 1

    if [ "$socket_gid" = "0" ]; then
        return 1
    fi

    group_name="$(getent group "$socket_gid" | cut -d: -f1 || true)"
    if [ -n "$group_name" ]; then
        usermod -aG "$group_name" "$DEV_USER" || return 1
    else
        if getent group docker >/dev/null; then
            groupmod -g "$socket_gid" docker || return 1
        else
            groupadd -g "$socket_gid" docker || return 1
        fi
        usermod -aG docker "$DEV_USER" || return 1
    fi

    rm -f "$TARGET_SOCKET"
    ln -sfn "$HOST_SOCKET" "$TARGET_SOCKET" || return 1
}

setup_socket_proxy() {
    rm -f "$TARGET_SOCKET"

    socat \
        "UNIX-LISTEN:${TARGET_SOCKET},fork,mode=660,user=${DEV_USER},group=${DEV_USER}" \
        "UNIX-CONNECT:${HOST_SOCKET}" \
        >/dev/null 2>&1 &

    for _ in $(seq 1 50); do
        if [ -S "$TARGET_SOCKET" ]; then
            return 0
        fi
        sleep 0.1
    done

    echo "[docker-init] WARNING: socket proxy did not become ready." >&2
    return 1
}

if ! setup_group_access; then
    echo "[docker-init] Using a local Unix socket proxy for host socket access." >&2
    setup_socket_proxy || true
fi

exec gosu "$DEV_USER" "$@"
