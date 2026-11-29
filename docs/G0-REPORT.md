# G0 基线审计报告

日期：2026-11-29  
分支：`migration/go-backend`  
基线：`67159de17a7559aadd1d4927faf7ef04b344455b`  
Gate：**BLOCKED**

## 1. 完成情况

| 项目 | 结果 | 证据 |
|---|---|---|
| 固定基线 | 完成 | 基线 commit/版本/日期见 `docs/baseline.md` |
| 基线 CI | 通过 | run 46135260488，后端 1832 passed / 4 skipped，前端 44 passed |
| 路由清单 | 初稿 215 条 | `docs/api-parity.csv`，由 AST 提取 |
| 前端调用 | 初稿 223 条 | `docs/frontend-api-map.csv` |
| 数据库 schema | 43 张表 | `docs/schema-matrix.csv`，临时空库导出 |
| 15 页面矩阵 | 初稿 | `docs/feature-matrix.md` |
| 115 能力矩阵 | 全部未验证 | `docs/drive-capabilities.md` |
| 依赖/许可证 | 初稿，含阻断 | `docs/dependency-lock.md` |

## 2. 已验证事实

- 基线版本为 `3.7.4`；计划书基线 commit 已在 `origin/main`。
- 原版是 Python/FastAPI + SQLite + Vue3 单镜像，不是 Go。
- 当前仓库没有 `go.mod/go.sum`、没有 Go 源码、没有 115 Go adapter。
- 基线测试在 Linux CI 通过；本机 Windows 存在已知路径名失败，不作为 Linux 结论。
- 新库初始化后 43 张业务表，含 `organize_jobs/items`、`playbacks`、`output_registry/owned_outputs`、`share_strms/share_watchlist`、`archive_*`、`resource_inbox/feeds/subscriptions`、`emby_outbox/deliveries`、`events/notifications` 等。
- 原版 115 依赖是 `p115client==0.0.9.7.2`（MIT），不是 115driver。
- 115driver 的 GitHub license 元数据为 `NOASSERTION`；OpenList 为 AGPL-3.0；115-sdk-go 为 Apache-2.0。

## 3. 未完成 / 阻断

1. **Go SDK 未选定**：没有固定 tag/commit，没有编译，没有 context/timeout/retry/transport 验证。
2. **许可证阻断**：115driver `NOASSERTION`，未澄清前不得分发。
3. **真实 115 未授权**：未做登录、分页、写入、回收、分享、离线、直链测试。
4. **API 合同未逐条审计**：215 条路由的 request/response/error/auth/csrf/side_effect 仍为空；不能据此进入 G1 实现。
5. **页面 E2E 未生成**：15 页面只有静态调用计数，没有 Playwright/真实网络快照。
6. **基线镜像 digest 未记录**：NAS 3.7.4 镜像已被 3.7.5 替换。
7. **Go 工具链未固定**：本机未确认 Go 安装。

## 4. 关键架构风险

- 原版 Web/Worker 双进程与唯一 115 限流器不能直接改成多写者；G2 必须先落地单 gateway。
- `organize_jobs/items`、`playbacks`、`output_registry` 的旧语义不能重命名；Go 必须读取现有 JSON config/manifest。
- Fernet/Scrypt 密钥格式未做合成向量验证，不能在 G1 覆盖旧凭证。
- 历史 `/play`、`/play115`、SSE、Webhook、静态路由不在 OpenAPI 自动文档内，必须手工登记。
- 原版前端不重写；Go 必须优先兼容现有 223 条前端调用，而不是另造 API。

## 5. 下一步（G0 继续）

1. 选定 Go 版本和可分发 115 adapter；澄清 115driver 许可证或改用 Apache-2.0 的 115-sdk-go/自有 adapter。
2. 用隔离测试账号执行只读能力探针，写 `docs/drive-capabilities.md` 的实际请求/响应证据。
3. 逐条补齐 215 条 API 的合同字段，至少覆盖 15 页面 P0 端点。
4. 生成 15 页面 Playwright smoke 和网络快照。
5. 记录基线镜像 digest 和 Go 工具链版本。
6. 重新评审 G0 Gate；未通过前不创建 G1 业务实现。

## 6. 数据安全声明

本次 G0 未修改正式数据库、未调用真实 115 写接口、未删除任何文件、未修改 NAS 容器、未启用真实 Emby 写库、未启动 Go 服务。
