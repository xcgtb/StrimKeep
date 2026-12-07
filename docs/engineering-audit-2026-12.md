# StrimKeep 工程化审计（v3.7.25，2026-12）

> 承接 `docs/architecture-audit-2026-11.md`，那份偏「功能与架构」；这份偏「工程化债」：
> 逐页看前端、逐模块看后端，把「哪些债该还、怎么还、还多少」列清楚，并补齐缺失的工程化工具链。

## 0. 一句话结论

**治理逻辑、测试、CI 门禁已经相当成熟；真正的债不在功能，在「工程化底座」：**
无 `.editorconfig`、`.gitattributes` 只覆盖 3 种脚本、无 ESLint/Prettier、前端 300 处 `any`、后端 77 处 `except Exception`、
两大页面 Explore/Inventory 单文件超 950 行且模板压成单行。这些不修，新代码会继续往一个方向劣化。

## 1. 量化盘点（与 2026-11 审计对照）

| 项目 | 2026-11 | 现在 | 趋势 |
|---|---:|---:|---|
| 后端模块 | 92 个 `.py` | ~120 个 | 拆分中 |
| `organizer.py` | 3,306 行 | 2,972 行 | ↓ 已拆识别/缓存/迁移 |
| `share_service.py` | 1,117 行 | 1,094 行 | ↓ 已拆 URL/识别/检查/清理 |
| `main.py` | 1,493 行 | 1,529 行 | ↑ 仍是最重的路由/装配 |
| `cloud115.py` | 1,517 行 | 1,352 行 | ↓ |
| `sync.py` | 1,213 行 | 1,322 行 | ↑ |
| 前端页面 | 30 个 Vue | 59 个 Vue | 页面 + 组件都在涨 |
| `Inventory.vue` | 940 行 | 980 行 | ↑ 拆出 Orphans 后本体仍大 |
| `Explore.vue` | — | 1,204 行 | ↑ 新增多目录后成为最大页面 |
| 前端 `any` | — | **300 处**（含 32 处 `Promise<any>`） | 未治理 |
| 后端 `except Exception` | 199 处 | **77 处** | ↓ 但 organizer 仍有 35 |
| 直接 SQL | 666 处 | organizer 106 / notifications 59 / main 54 | 仍分散 |
| 后端测试 | 197 文件 / 1,674 通过 | 197+ 文件 / 1,704+ 通过 | ↑ |
| 前端测试 | 11 纯 TS | 13 TS + browser_workflows | ↑ 仍无组件测试 |

含义：**方向是对的（拆大文件、收口请求、补迁移），但工具链底座没跟上**，导致「类型债」和「格式债」没有被自动化拦住。

## 2. 逐页前端债务

> 路由 18 条，核心页面 16 个。轮询已基本收口到 `useVisiblePolling`/`usePageActivity`，仅少数特殊场景（二维码登录、3 秒 watch、SSE 事件）保留裸 `setInterval`，属合理。

| 页面 | 行数 | 主要债务 | 建议 |
|---|---:|---|---|
| Explore（影视探索） | 1,204 | 最大页面；豆瓣/猫眼/腾讯三套目录源与 TMDB 分支全堆在一个文件；`Promise<any>`；`load()` 里分支多 | 拆 `ExploreCatalog.vue`（非 TMDB 源）+ `composables/useExplore.ts`；补 `ExploreItem` 之外的 API 类型 |
| Inventory（库存管理） | 980 | 46 行超 400 字符；状态/筛选/治理/残留/缺集/审计全在一处；大量 `ref<any>` | 已拆 Orphans，继续拆 `InventoryFilters` / `GovernancePlan`（后端 `inventory_plans` 已独立） |
| app.css | 897 | 全局样式无分层，主题变量与组件样式混 | 拆 `theme.css` / 页面级 scoped；先只加变量分层注释 |
| EmbyProxyServers | 358 | 单文件多实例配置 + 表格 | 抽 `EmbyServerRow.vue` |
| Channels | 337 | 频道监控列表 + 详情 + 规则混排 | 抽 `ChannelDetail.vue` |
| LibraryCovers | 293 | 封面库 + 图片预览逻辑 | 抽 `CoverPreview.vue` |
| Subscriptions | 292 | 订阅列表 + 编辑器（已有 `SubscriptionEditorForm`） | 列表/编辑器已分离，剩余为状态量 |
| Tasks | 278 | 任务状态由前端拼（`taskView.ts` 已收口映射） | 保持，补 Task DTO 类型 |
| Settings | 234 | 11 行超 400 字符；服务/通知/API 多区块一页 | 抽 `SettingsSection.vue` 通用壳 |
| Sync / SyncProfiles | 185 / 232 | 两份 STRM 配置 UI，概念重叠 | 合并为单一「STRM 输出」入口前先评审 |
| App.vue | 198 | 登录/导航/主题/请求装配 | 请求已下沉 `client.ts`，剩余为布局壳 |
| 其余（Overview/ShareStrm/Intake/Organize/Recognize/Logs/Account 等） | < 210 | 体积可控，问题主要是 `any` 与压缩模板 | 跟随统一类型化 |

**共性债（比单个页面更重要）：**

1. **类型债**：`props.api(...)` 返回 `Promise<any>`，页面 `ref<any>` 遍地（300 处）。接口字段改名/语义变化只在运行时暴露，`vue-tsc` 兜不住。
2. **格式债**：无 Prettier，模板大量压成单行（Inventory 46 行超 400 字符），diff 可读性差、review 靠肉眼。
3. **组件复用**：`PageHeader` / `SettingCard` 已抽出，但「页面级 tab 壳」「加载/空/错误三态」仍每页各写一套。

## 3. 后端模块债务

| 模块 | 行数 | 主要债务 |
|---|---:|---|
| organizer.py | 2,972 | `except Exception` 35、直接 SQL 106；识别/计划/执行/发布/清理仍在一类 |
| main.py | 1,529 | 路由装配 + lifespan + middleware + auth 未拆；直接 SQL 54 |
| cloud115.py | 1,352 | 115 协议与业务耦合，未落 `CloudDrive` Protocol（2026-11 已提 P2） |
| sync.py | 1,322 | `except Exception` 16；扫描与 inventory 仍有口径差异 |
| share_service.py | 1,094 | `except Exception` 12、直接 SQL 52；编排与状态机仍耦合 |
| notifications.py | 943 | 直接 SQL 59；Telegram 消息格式与通道耦合 |
| emby_proxy.py / emby.py | 902 / 972 | 错误码各自定义，未落 `MediaServer` Protocol |
| channel_monitor.py | 861 | 直接 SQL 55 |
| inventory_api.py / inventory_preview.py | 891 / 741 | 预览/执行/删除 adapter 仍有重复校验 |

**共性债：**

1. **宽泛异常**：`except Exception` 77 处，失败被折叠成一句话，线上定位靠日志；应换成领域异常 + 明确失败阶段。
2. **直接 SQL**：业务模块仍直接 `execute/fetchall`，没有统一的 repository 层（store.py 已是准 repository，但没被强制使用）。
3. **Protocol 未落地**：2026-11 已定义 `ports.py`（CloudDrive/MediaServer/Notifier），webhook 已接，但 cloud115/emby 仍是具体类直连。

## 4. 工程化工具链缺口（本次补齐）

| 缺口 | 影响 | 处理 |
|---|---|---|
| 无 `.editorconfig` | 不同编辑器缩进/编码不一致 | ✅ 已新增 |
| `.gitattributes` 只覆盖 `.sh/.yml/.yaml` | `.py/.ts/.vue` 在 Windows 上会被存成 CRLF，反复造成整文件 diff（已实际发生过多次） | ✅ 已扩充到全部文本源码 + 二进制排除 |
| 无 ESLint | 类型债、死变量、错误用法没人拦 | ✅ 已引入 flat config（宽松起步） |
| 无 Prettier | 压缩模板、单行函数继续扩散 | ✅ 已引入 + `format` 脚本 |
| 无 `lint`/`format` 脚本 | 无法在本地/CI 统一检查 | ✅ 已加 `lint`/`format`/`format:check` |

## 5. 路线图

| 阶段 | 目标 | 验收 |
|---|---|---|
| 0（本次） | 补齐 `.editorconfig` / `.gitattributes` / ESLint / Prettier | `npm run lint`、`format:check` 可运行；build/test 不回归 |
| 1 | 前端 API 类型化：建 `src/api/types.ts`，先覆盖 Explore/Inventory/Tasks 的响应 | `Promise<any>` 归零（目标从 32 → 0） |
| 2 | 拆 Explore / Inventory 大页面为组件 + composable | 两页面各 < 500 行；组件测试补 3–5 个 |
| 3 | 后端 `except Exception` 收口为领域异常 | organizer/sync/share 写路径归零 |
| 4 | 落地 `CloudDrive` / `MediaServer` Protocol（123/Alist 只读、Jellyfin） | 新增适配器不改业务层 |
| 5 | CI 加 `lint` / `format:check` 门禁（代码清干净后） | 不合规不让 merge |

原则沿用 2026-11：**删除优先于新增、先拆纯函数、不做大爆炸重构**。工具链先「可运行、不阻断」，等代码清干净再进 CI 门禁。
