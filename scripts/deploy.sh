#!/bin/sh
# sh scripts/deploy.sh <镜像标签、仓库摘要或本机镜像 ID> [要备份的旧镜像]
set -eu
umask 077
root=${STRIMKEEP_HOME:-$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)}
cd "$root"
. ./scripts/image_id.sh
[ -n "${1:-}" ] || { echo '用法：deploy.sh <目标镜像> [要备份的旧镜像]' >&2; exit 2; }

target=$(image_id "$1")
mkdir -p .strimkeep-deploy
exec 9>.strimkeep-deploy/lock
flock -n 9 || { echo '同一项目已有部署进行中' >&2; exit 1; }
record=$(mktemp -d "$PWD/.strimkeep-deploy/$(date +%Y%m%d-%H%M%S)-XXXXXX")
echo "部署记录：$record"
printf '%s\n' "$1" > "$record/requested"
printf '%s\n' "$target" > "$record/target-id"
echo verifying > "$record/status"
finish() {
    result=$?
    if [ "$result" -ne 0 ]; then
        printf 'failed (%s, exit %s)\n' "$(cat "$record/status")" "$result" > "$record/status"
    fi
}
trap finish EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
if [ "${SKIP_VERIFY:-0}" = 1 ]; then
    echo '已按 SKIP_VERIFY=1 跳过测试' >&2
    echo skipped > "$record/gate"
else
    sh scripts/verify.sh "$target"
    echo passed > "$record/gate"
fi

# 先按实际 Compose 项目解析已有服务，再在原有文件链末尾叠加一个仅含 image 的覆盖。
echo inspecting > "$record/status"
previous=$(docker compose ps -a -q strimkeep)
old_id=''
if [ -n "$previous" ]; then
    old_id=$(docker inspect --format '{{.Image}}' "$previous")
    docker tag "$old_id" "strimkeep-verified:${old_id#sha256:}"
    printf '%s\n' "$old_id" > "$record/previous-id"
fi
if [ -n "${2:-}" ]; then
    expected_old=$(image_id "$2")
    [ "$old_id" = "$expected_old" ] || { echo '旧镜像与现有容器不一致，已停止部署' >&2; exit 1; }
    echo backup > "$record/status"
    if [ -z "${SK_BACKUP:-}" ] || [ "$SK_BACKUP" -ef scripts/backup.sh ]; then
        data=${STRIMKEEP_DATA_DIR:-$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Source}}{{end}}{{end}}' "$previous")}
        [ -n "$data" ] && [ -f "$data/config/master.key" ] || { echo '未找到旧实例数据目录或密钥' >&2; exit 1; }
        sh scripts/backup.sh "$data" "${SK_BACKUP_DIR:-$PWD/backups}"
    else
        # 保留外部 sk-backup.sh 的历史参数协议。
        sh "$SK_BACKUP" "deploy-$(date +%Y%m%d-%H%M%S)" "${2#strimkeep:}"
    fi
fi

echo pinning > "$record/status"
pin=$(docker image inspect --format '{{if .RepoDigests}}{{index .RepoDigests 0}}{{end}}' "$target")
if [ -z "$pin" ]; then
    pin="strimkeep-verified:${target#sha256:}"
    docker tag "$target" "$pin"
fi
version=$(docker run --rm --entrypoint python "$target" -c 'import strimkeep; print(strimkeep.__version__)')
printf '%s\n' "$version" > "$record/version"
printf 'services:\n  strimkeep:\n    image: "%s"\n' "$pin" > "$record/image.yml"

base_hash=$(docker compose config --hash strimkeep)
environment=$(docker compose config --environment | sed -n '/^COMPOSE_FILE=/p; /^COMPOSE_PATH_SEPARATOR=/p')
files=$(printf '%s\n' "$environment" | sed -n 's/^COMPOSE_FILE=//p')
separator=$(printf '%s\n' "$environment" | sed -n 's/^COMPOSE_PATH_SEPARATOR=//p')
separator=${COMPOSE_PATH_SEPARATOR:-${separator:-:}}
files=${COMPOSE_FILE:-$files}
if [ -z "$files" ]; then
    for file in compose.yaml compose.yml docker-compose.yml docker-compose.yaml; do
        if [ -f "$file" ]; then files=$file; break; fi
    done
    [ -n "$files" ] || { echo '找不到当前项目的 Compose 文件' >&2; exit 1; }
    for file in compose.override.yml compose.override.yaml docker-compose.override.yml docker-compose.override.yaml; do
        if [ -f "$file" ]; then files="$files$separator$file"; break; fi
    done
fi
export COMPOSE_FILE="$files"
[ "$(docker compose config --hash strimkeep)" = "$base_hash" ] || {
    echo '解析后的服务配置与当前项目不一致，请显式指定 COMPOSE_FILE' >&2; exit 1
}
export COMPOSE_FILE="$files$separator$record/image.yml"
selected=$(docker compose config --images strimkeep)
printf '%s\n' "$selected" | grep -Fxq -- "$pin" || {
    echo 'Compose 未选中验证过的镜像' >&2; exit 1
}
[ "$(docker image inspect --format '{{.Id}}' -- "$pin")" = "$target" ] || {
    echo '镜像引用已变化，已保留现有容器' >&2; exit 1
}
echo creating > "$record/status"
docker compose up --no-start --no-deps --no-build --pull never --force-recreate strimkeep
cid=$(docker compose ps -a -q strimkeep)
actual=$(docker inspect --format '{{.Image}}' "$cid")
printf '%s\n' "$actual" > "$record/actual-id"
[ "$actual" = "$target" ] || { echo '新容器镜像 ID 不匹配，已阻止启动' >&2; exit 1; }
echo starting > "$record/status"
docker start "$cid" >/dev/null

started=$(docker inspect --format '{{.State.StartedAt}}' "$cid")
docker exec -i "$cid" python - "$version" "$started" < scripts/deployment_ready.py
[ "$(docker compose ps -q strimkeep)" = "$cid" ] || { echo '就绪检查期间容器已变更' >&2; exit 1; }
echo ready > "$record/status"
printf '部署完成：版本 %s，运行镜像 %s\n' "$version" "$actual"
