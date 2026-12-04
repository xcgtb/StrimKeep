# 飞牛上的镜像验证、部署与回退

在实际运行 StrimKeep 的 Compose 项目目录执行以下命令。准备好与候选版本配套的 `backend/tests` 和 `scripts`，沿用启动该项目时的项目名、环境和 Compose 文件顺序。宿主机需要 Docker Compose v2、`flock` 和 `timeout`。在线备份需要宿主机有 sqlite3 或 Python 3。

## 验证并升级

```sh
image=ghcr.io/xcgtb/strimkeep:latest
docker pull "$image"
sh scripts/verify.sh --check-list

# 首次使用门禁时，将 pytest 安装到专用卷。
docker run --rm -v sk_pylibs:/deps --entrypoint python "$image" \
    -m pip install -t /deps pytest==9.1.1

# 从正在运行的实例获取旧镜像 ID。两步都成功才会部署并备份。
running=$(docker compose ps -q strimkeep) &&
old=$(docker inspect --format '{{.Image}}' "$running") &&
sh scripts/deploy.sh "$image" "$old"
```

脚本优先使用本地镜像。开头的 pull 用于主动刷新标签，也可直接指定已下载的版本摘要。首次部署没有旧容器，只传目标镜像。若只想验证，可运行 `sh scripts/verify.sh "$image"`。14 组测试按顺序在临时容器里执行，每组有独立的数据卷，后端和前端构建产物来自镜像。

提供旧镜像参数后，部署脚本会核对现有容器，读取其 `/data` 挂载，在项目的 `backups/` 生成配对的数据库快照与密钥。可通过宿主机变量 `STRIMKEEP_DATA_DIR` 和 `SK_BACKUP_DIR` 指定数据及备份目录。已有自定义备份脚本可显式设置 `SK_BACKUP`，该脚本接收备份标签与旧版本参数，失败会中止部署。

脚本在现有 Compose 文件链末尾附加一份只指定服务镜像的配置。它只重建 StrimKeep，先核对新容器的实际镜像 ID，再启动。就绪验收要求接口返回目标版本、状态正常，并且新容器启动后已有 Worker 和调度器的有效心跳。配置合并规则见 [Docker Compose 文档](https://docs.docker.com/compose/how-tos/multiple-compose-files/merge/)。

## 查记录和回退

每次运行会打印自己的记录目录。将下列 `record` 替换为那次部署打印的路径。

```sh
record='.strimkeep-deploy/替换为本次记录目录'
cat "$record/status" "$record/gate" "$record/target-id" "$record/actual-id"
docker inspect --format '{{.Image}}' "$(docker compose ps -q strimkeep)"
```

成功时 `status` 是 `ready`，`gate` 是 `passed`，三个镜像 ID 一致。这里的 ID 标识当前平台的本地镜像。仓库摘要和多架构索引摘要可以是不同的值。`previous-id` 记录被替换的镜像，脚本也为它保留本地标签。普通 Compose 命令再次重建时会重新读取原配置中的镜像，后续升级或回退请继续通过部署脚本选择目标。

确认旧版本兼容当前数据库后，使用与旧版本配套的测试并执行回退：

```sh
previous=$(cat "$record/previous-id") && sh scripts/deploy.sh "$previous"
```

若旧镜像已有可信的验证记录，而现有测试针对新版本，可显式使用 `SKIP_VERIFY=1 sh scripts/deploy.sh "$previous"`。本次记录将标明 `skipped`，仍会检查实际镜像、就绪接口和新心跳。回退镜像不会回退数据格式。如果旧版本无法读取升级后的数据库，应先停服并恢复配对的数据库与密钥，再启动旧版本。详见[备份与恢复](BACKUP_RESTORE.md)。

测试失败时原容器继续运行。进入容器替换阶段后遇到错误，查看 `status` 和 `docker compose ps -a`；镜像 ID 不符会阻止新容器启动，就绪超时则需检查新容器日志后决定修复或回退。

## 门禁用例的维护

增加或移除功能时同步更新 `scripts/verify.sh` 中的分组清单。同步的本地扫描、增量触发、库存过期项及孤立项，分别由 `test_sync_local_scan.py`、`test_sync_incremental.py`、`test_inventory_stale.py` 和 `test_inventory_orphans.py` 覆盖。已下线的旧台账巡检无需恢复，其余仍在使用的边界（例如离线链接批量上限）归入相应功能的测试。仓库版本、前端源码与部署文件之间的一致性由 CI 针对源码检验。
