# 备份与恢复

数据库是单个 SQLite 文件（`data/data/state.db`，WAL 模式），`config/master.key` 用来解密
其中的敏感设置（播放地址、cookie、115 凭据等）。**两者必须成对备份**，只备份 `.db` 恢复后
加密字段读不出来。

## 备份

```sh
# 仓库根目录；默认 ./data -> ./backups，保留 14 份
sh scripts/backup.sh
# 指定目录与保留份数
sh scripts/backup.sh /path/to/StrimKeep/data /mnt/usb/sk-backup 30
```

脚本行为：

1. 用 `sqlite3 .backup`（无 CLI 时退回 Python 的 `backup()` API）生成一致快照，
   **不停服、不复制 WAL/SHM**；
2. 写完先自检「能打开、能读 `sqlite_master`」，再改名成正式文件（避免半成品被当成备份）；
3. 连同 `config/master.key` 一起拷走（权限 600）；
4. 只保留最近 N 份。

> 不要用 `cp state.db`：WAL 模式下可能拿到未合并提交的中间状态，恢复后可能
> `database disk image is malformed`。

## 恢复网页下载的 ZIP 或升级前的 ZIP

先停止使用目标数据目录的 StrimKeep 容器、Worker 和维护脚本。在安装了本版本后端的环境中运行下面的命令，第二个参数是包含 `data/` 和 `config/` 的目录。可以先恢复到空目录做演练。

```sh
python -m strimkeep.backup backup.zip /path/to/empty-restore
```

指定已有数据库时，加 `--force` 表示确认覆盖。程序先在目标文件系统的临时目录中核对清单、哈希、数据库结构和密钥解密能力，验证通过后再切换数据库和密钥。数据目录、其 `data/` 和 `config/` 子目录需要位于同一文件系统。使用旧版本程序时同样需要先停服。

若切换期间进程中断，保持停服并再次运行同一条恢复命令。程序先找回切换前的数据库、密钥及 SQLite 日志，再执行恢复。若希望继续使用原库，重新运行时省略 `--force`，看到“目标已有 state.db”表示已回到原库并停止覆盖。

## 恢复 backup.sh 生成的数据库和密钥文件

```sh
docker compose stop strimkeep                      # 先停，避免写冲突
cp backups/state-<时间>.db data/data/state.db      # 覆盖
cp backups/master-<时间>.key data/config/master.key
rm -f data/data/state.db-wal data/data/state.db-shm # 残留日志必须清掉
docker compose up -d
curl -s http://127.0.0.1:9000/health/ready          # 期望 version 与数据一致、status=ready
```

恢复后检查三件事：`/health/ready` 为 `ready`、任务中心能看到历史任务、日志中心有恢复前的事件。

## 建议节奏

- 每日一次 `scripts/backup.sh`（cron 或宿主机定时任务），保留 14–30 份；
- 使用部署脚本升级时，传入当前容器镜像 ID 作为第二个参数，即可在替换容器前自动备份。见[飞牛部署与回退](NAS_DEPLOY.md)。
- 每季度做一次**真实恢复演练**（拷到临时目录起一个容器验证），否则备份等于没有。
