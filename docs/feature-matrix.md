# 功能迁移矩阵

状态：G0 初稿。页面行只表示前端入口，子组件 API 计入对应页面；所有 Go 状态均为 `NOT_STARTED`，除已注明 `BLOCKED` 的能力。

| ID | 页面 / 源码 | 前端 API 调用数 | Go 模块候选 | G0 证据 | 迁移状态 |
|---|---|---:|---|---|---|
| OV | `Overview.vue` + `CloudEntryList.vue` | 3 | health / inventory read model | 路由 `console_api.py` dashboard/activity | NOT_STARTED |
| EX | `Explore.vue` | 4 | subscription / intake | `explore_api.py`、`resource_discovery.py`、订阅端点 | NOT_STARTED |
| IV | `Inventory.vue` + `InventoryOrphans.vue` | 31 | inventory | `inventory_api.py`、`inventory_operations_api.py` | NOT_STARTED |
| AC | `Account.vue` + `CloudLoginDialog.vue` | 15 | cloud / auth | `console_api.py`、115 QR 路由 | NOT_STARTED |
| IN | `Intake.vue` + `Transfer.vue` + `Offline.vue` + `TransferDirectories.vue` | 27 | intake | `offline_api.py`、`transfer_api.py`、`resource_inbox.py` | NOT_STARTED |
| SH | `ShareStrm.vue` + `ShareProfile.vue` | 15 | strm / task | `share_api.py`、`share_service.py` | NOT_STARTED |
| CH | `Channels.vue` | 12 | channel | `channels_api.py`、`channel_monitor.py` | NOT_STARTED |
| OR | `Organize.vue` + `Upgrade.vue` | 10 | organize / task / quality | `main.py` organize 路由、`organizer.py`、`quality.py` | NOT_STARTED |
| RE | `Recognize.vue` + `TmdbLookup.vue` + `ManualMatch.vue` | 7 | recognition | `organize/preview`、recognition aliases、TMDB | NOT_STARTED |
| ST | `Sync.vue` + `SyncProfiles.vue` | 24 | strm | `phase5_api.py`、`sync.py`、`rebuild.py` | NOT_STARTED |
| EM | `EmbyProxy.vue` + `EmbyProxyServers.vue` + `EmbyMapping.vue` + `DeepDeleteHistory.vue` | 14 | emby / playback | `emby_proxy_api.py`、`media_info_log.py`、`emby.py` | NOT_STARTED |
| TA | `Tasks.vue` | 8 | task | `main.py` tasks/SSE、`commands.py` | NOT_STARTED |
| HE | `SystemHealth.vue` | 1 | health / storage | `health_api.py`、`metrics.py` | NOT_STARTED |
| LO | `Logs.vue` | 2 | health / task | `console_api.py` logs/events/export | NOT_STARTED |
| SE | `Settings.vue` | 29 | config / auth / notify / storage | `main.py` settings、`console_api.py`、notifications | NOT_STARTED |

## 共享前端组件

`App.vue` 负责登录、会话、全局配置和导航，包含 5 个 API 调用；`DirectoryPicker.vue` 1 个；这些不是独立路由，但必须在 G12 一并验证。

## G0 审计备注

- 前端调用数是静态提取值，动态拼接路径和 `fetch` 调用仍需逐文件复核。
- `Resources.vue` 是 15 个 API 调用，但当前路由重定向到 `Intake.vue`；保留兼容或明确退役需在 G12 决策。
- 15 个页面之外还有 `LibraryCovers.vue`、`AutomationSettings.vue` 等子组件，需在 G12 递归覆盖。
- 页面数量不是验收充分条件；每个页面必须绑定真实后端合同测试 ID。
