# StrimKeep 依赖与目录重构方案（v3.7.25，2026-12）

> 数据来自 `scripts/deps_audit.py`（ast 解析真实 import，不误伤 docstring）。
> 目标：把 120 个平铺文件的「屎山」改成有边界的分层结构，并切断功能衔接上的环。

## 1. 量化现状（ast 实测）

| 指标 | 数值 | 说明 |
|---|---:|---|
| 真实循环依赖 | **3 对** | 见下（已修 2 对） |
| `cloud115` 被直连 | 28 个模块 | 业务层绕过 `ports.CloudDrive` Protocol 直接 import 具体类 |
| `media` 被依赖 | 27 个模块 | 领域模型，健康 |
| `main` 引入兄弟模块 | 37 个 | 路由 + 装配 + 生命周期全在一个文件 |
| `organizer` 引入兄弟模块 | 36 个 | 上帝类 |
| 纯叶子模块 | 27 个 | identity / playaddr / ports / schema_migrations 等，天然可下沉 |
| 平铺文件 | 120 个 `.py` | 全部在 `strimkeep/` 根，无 domain/adapters/store/api 分层 |

## 2. 循环依赖（已修 2 / 剩 1）

| 环 | 成因 | 处理 |
|---|---|---|
| ~~`jobs ↔ store`~~ | jobs 为拿 `TRANSFER_SECRET` import store；store.jobs 惰性 import Jobs | ✅ 常量移到 `core.py`（叶子），环断开 |
| ~~`inventory_api ↔ inventory_operations_api`~~ | 互相取 `inventory_config_value` / `PlanRequest` | ✅ `InventoryConfig`+`inventory_config_value` 抽到新叶子 `inventory_config.py` |
| `deep_delete ↔ inventory_delete_adapter` | `cleanup_empty_work`（adapter）与 `guarded_managed_delete*`（deep_delete）互相调用 | ✅ `cleanup_empty_work` 移回它的家 `inventory_orphans.py`，`deep_delete`/`adapter` 都从 orphans import，环断开 |

## 3. 剩余环的修法（`deep_delete ↔ inventory_delete_adapter`）

- `inventory_delete_adapter` 定位是「低层删除原语」，`deep_delete` 是「深度删除编排」。
- `guarded_managed_delete*` 现在住在 `deep_delete.py`，却被 adapter 调用——方向反了。
- 修法：把 `guarded_managed_delete` / `guarded_managed_delete_many` 从 `deep_delete.py` 下移到 `inventory_delete_adapter.py`（它们本就是「带核验的删除」原语）；`deep_delete.py` 只保留队列/批次/预演编排，并 import adapter。`cleanup_empty_work`（删空 TMDB 目录）留在 adapter。这样依赖单向：`deep_delete → inventory_delete_adapter`。

## 4. Protocol 边界（功能衔接）— ✅ 已完成

`ports.py` 已定义 `CloudDrive` / `MediaServer` / `Notifier`。业务层原来 28 处直接 import `cloud115`（绝大多数是 `CloudError`/`fatal`/`FATAL_CODES` 错误符号，`Cloud115` 类本身只在组合根 main/worker 实例化）。

- 处理：抽取 `adapters/cloud_errors.py`（`CloudError`/`fatal`/`FATAL_CODES`/`playback_request`/`unescape_115_charref`），`cloud115.py` 改为 re-export，业务层只依赖 `cloud_errors`，不再 import 具体 `cloud115`。
- 结果：业务层（app/api/workers）与 115 具体实现解耦；`Cloud115` 类仍只在组合根实例化。

## 5. 目录分层目标（分阶段迁移，每步全量测试）

```
strimkeep/
  domain/            # 纯逻辑，无 I/O、无 store、无 cloud（先迁叶子）
    media.py quality.py organize_options.py strm_options.py playaddr.py
    identity.py intake_policy.py message_templates.py core.py audio.py
    inventory_rules.py inventory_partition.py inventory_stale.py
    inventory_revision.py inventory_plans.py inventory_scope.py
    library_name.py library_mapping.py recognition_aliases.py
    recognition_scorer.py fsutil.py fsops.py probe.py
  ports.py           # Protocol（CloudDrive/MediaServer/Notifier）
  adapters/          # 外部 I/O（依赖 ports.py，不依赖 app）
    cloud115.py emby.py emby_connection.py emby_proxy.py emby_adapter.py
    emby_libraries.py library_covers.py library_cover_image.py
    tmdb_client.py telegram_bot.py telegram_session.py telegram_security.py
    webhook_notifier.py network.py
  store/             # 持久化（只依赖 domain）
    store.py schema_migrations.py db_worker.py cache.py jobs.py
  app/               # 应用服务编排（依赖 domain + ports + adapters + store）
    organizer.py share_service.py sync.py deep_delete.py upgrade.py
    subscriptions.py resource_discovery.py resource_inbox.py transfer.py
    cleanup.py archive.py backup.py notifications.py tasks.py
  api/               # HTTP 路由（只装配，不含业务）
    main.py *_api.py
  workers/           # 后台进程
    worker.py supervisor.py housekeeping.py channel_monitor.py
```

迁移顺序（每步跑全量测试 + `deps_audit.py` 确认无新环）：
1. 断剩余环（§3）。
2. `domain/` 下沉叶子模块（27 个，最安全，先做）。
3. `adapters/` 下沉外部 I/O，同时把业务层改成依赖 `ports.CloudDrive`。
4. `store/` + `api/` + `app/` + `workers/` 收尾。
5. 拆 `main.py` 的 lifespan/middleware/auth/静态服务。

原则：**每步只动一类、保留 re-export 兼容旧 import、全量测试兜底**，不做一次性大爆炸。
