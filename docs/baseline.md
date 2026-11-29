# StrimKeep Go 迁移基线

状态：G0 审计中，未通过 Gate。

## 固定基线

| 项目 | 值 |
|---|---|
| 原版仓库 | `xcgtb/StrimKeep` |
| 行为基线 commit | `67159de17a7559aadd1d4927faf7ef04b344455b` |
| 基线日期 | 2026-11-28 18:27:18 +0800 |
| 基线说明 | `perf(inventory): 小批缺集对照与单条重试` |
| 基线版本 | `3.7.4` |
| 迁移分支 | `migration/go-backend` |
| 基线 CI | [run 46135260488](https://github.com/xcgtb/StrimKeep/actions/runs/46135260488)，success |
| 基线后端测试 | `1832 passed, 4 skipped`（CI，2026-11-28） |
| 基线前端测试 | `44 passed`（CI，2026-11-28） |
| 基线镜像 digest | **未取得**；本地/NAS 的 3.7.4 镜像已被 3.7.5 替换，需从 GHCR manifest 或发布记录补录 |
| 基线 Go 工具链 | 本机未确认安装；G0 需固定版本并写入 `docs/dependency-lock.md` |

## 代码规模与结构

- 后端：`backend/strimkeep/*.py`，当前清单见仓库；路由自动提取得到 **215** 条 FastAPI 路由。
- 前端：`frontend/src`，15 个主页面（含 `Resources`/`Offline`/`Transfer` 历史重定向与子组件），前端 API 调用自动提取得到 **223** 条。
- 数据库：新库初始化后 **43** 张业务表；完整表/列/索引见 `docs/schema-matrix.csv`。
- 基线运行形态：单镜像，`/data`、`/strm`，端口 9000，Host network，supervisor 启动 Web/Worker。

## 基线行为来源

G0 只把以下文件当作行为证据，不把计划书示例接口当作既有 API：

- `backend/strimkeep/main.py`：认证、设置、整理配置、任务控制、历史播放、STRM 重写。
- `backend/strimkeep/store.py`：schema、加密设置、会话、索引、持久化。
- `backend/strimkeep/cloud115.py`：115 错误分类、限流、目录、分享、回收站、直链。
- `backend/strimkeep/organizer.py`、`quality.py`、`probe.py`、`media.py`：整理、识别、质量、FFprobe。
- `backend/strimkeep/tasks.py`、`commands.py`、`phase5_api.py`、`sync.py`：任务、调度、SSE、同步。
- `backend/strimkeep/offline_api.py`、`resource_inbox.py`、`share_api.py`、`transfer.py`：入库、收件箱、分享。
- `backend/strimkeep/inventory_api.py`、`inventory_*.py`：库存、治理、缺集。
- `backend/strimkeep/emby.py`、`media_info_api.py`、`deep_delete.py`：Emby、媒体信息、深删。
- `frontend/src/router.ts` 与 15 个页面及其子组件。

## 基线测试命令

```bash
cd backend
python -m pytest tests -q
cd ../frontend
npm ci
npm test
npm run build
```

CI 使用 Python 3.12、Node 22、Linux；本机 Windows 的 `test_app.py::test_inventory_uses_confirmed_nested_archive_path_with_no_share_library` 存在已知路径名失败，不作为 Linux 基线结论。

## 未完成项

- 基线镜像 digest 未记录。
- Go 版本、Go SDK commit、许可证审查未完成。
- 215 条 API 的 request/response/error/auth/csrf/side_effect 字段尚未逐条填写。
- 15 页面 E2E 快照尚未生成。
- 真实 115、Emby、Telegram、播放器测试未获授权，未执行。
