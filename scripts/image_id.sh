#!/bin/sh
# Resolve a request to the local platform's immutable Docker image ID.
# shellcheck shell=sh
image_id() {
    requested=$1
    if [ -z "$requested" ]; then
        requested=$(docker compose config --images strimkeep) || return 1
        if [ "$(printf '%s\n' "$requested" | wc -l)" -gt 1 ]; then
            # --images also lists dependencies. Select by service name in the effective model.
            command -v python3 >/dev/null || {
                echo '此项目包含依赖服务，请显式传入 StrimKeep 镜像' >&2; return 1
            }
            requested=$(docker compose config --format json strimkeep |
                python3 -c 'import json,sys; print(json.load(sys.stdin)["services"]["strimkeep"]["image"])') || return 1
        fi
    fi
    if ! id=$(docker image inspect --format '{{.Id}}' -- "$requested" 2>/dev/null); then
        docker pull -- "$requested" >&2 || return 1
        id=$(docker image inspect --format '{{.Id}}' -- "$requested") || return 1
    fi
    if ! printf '%s\n' "$id" | grep -Eq '^sha256:[0-9a-f]{64}$'; then
        echo "无法确定唯一的本机镜像 ID：$requested" >&2
        return 1
    fi
    printf '%s\n' "$id"
}
