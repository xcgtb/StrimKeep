#!/bin/sh
# NAS 镜像回归。复用 sk_pylibs 中的 pytest，每组使用独立的临时数据卷。
# 首次准备：docker run --rm -v sk_pylibs:/deps --entrypoint python <镜像> -m pip install -t /deps pytest==9.1.1
set -eu
PROJECT="${STRIMKEEP_HOME:-$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)}"
cd "$PROJECT"
. ./scripts/image_id.sh
IMAGE=$(image_id "${1:-}")
if [ "$#" -gt 0 ]; then shift; fi
if [ "$#" -eq 0 ]; then
    set -- tests/test_iteration1.py tests/test_iteration2.py tests/test_deep_delete.py \
        tests/test_app.py tests/test_organize.py tests/test_transfer.py tests/test_upgrade.py \
        tests/test_cleanup_candidates.py tests/test_empty_directories.py tests/test_recycle_readback.py \
        tests/test_recycle_small_videos.py tests/test_emby_delivery_states.py tests/test_emby_scan_fallback.py \
        tests/test_children_cache.py tests/test_library_covers.py tests/test_offline_receipts.py \
        tests/test_sync_incremental.py tests/test_phase5.py tests/test_media_info_removal.py
fi

work=$(mktemp -d)
cleanup() {
    if [ -s "$work/cid" ]; then
        docker rm -fv "$(cat "$work/cid")" >/dev/null 2>&1 || :
    fi
    rm -f "$work/cid"
    rmdir "$work"
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
printf '测试镜像：%s（%s 个目标）\n' "$IMAGE" "$#"

# 静态源码断言及派生 Python 进程也通过同一份镜像代码运行。
# PYTEST_EXTRA 保留原有的附加参数语义。
set -f
docker run --rm --cidfile "$work/cid" \
    -v "$PROJECT/backend/tests:/check/backend/tests:ro" \
    -v "$PROJECT/scripts/backup.sh:/check/scripts/backup.sh:ro" \
    -v "$PROJECT/docker-compose.yml:/check/docker-compose.yml:ro" \
    -v sk_pylibs:/opt/pylibs:ro -v /data -v /strm \
    -e PYTHONPATH=/app -w /check/backend --entrypoint sh "$IMAGE" -ec '
        ln -s /app/strimkeep strimkeep
        mkdir -p /check/frontend
        ln -s /app/static /check/frontend/dist
        exec python -c "
import sys
from pathlib import Path
import strimkeep
if Path(strimkeep.__file__).resolve().parent != Path(\"/app/strimkeep\"):
    sys.exit(\"测试加载了错误的后端源码\")
sys.path.append(\"/opt/pylibs\")
import pytest
sys.exit(pytest.main(sys.argv[1:]))
" "$@"
    ' sh "$@" -q --no-header -p no:cacheprovider --tb=line ${PYTEST_EXTRA:-}
