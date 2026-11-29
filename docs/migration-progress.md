# Go 后端迁移进度

| 阶段 | 状态 | Gate | 说明 |
|---|---|---|---|
| G0 基线冻结与能力审计 | IN_PROGRESS | BLOCKED | 已完成源码/路由/schema/页面初扫；Go SDK、许可证、真实 115 能力未验证 |
| G1 Go 工程底座 | NOT_STARTED | — | 依赖 G0 |
| G2 115 gateway | NOT_STARTED | — | 依赖 G0/G1 |
| G3 播放与 Emby 反代 | NOT_STARTED | — | — |
| G4 任务引擎 | NOT_STARTED | — | — |
| G5 识别/质量/媒体 | NOT_STARTED | — | — |
| G6 整理与洗版 | NOT_STARTED | — | — |
| G7 STRM/同步/分享 | NOT_STARTED | — | — |
| G8 入库/收件箱/离线 | NOT_STARTED | — | — |
| G9 Emby 交付/深删 | NOT_STARTED | — | — |
| G10 库存治理 | NOT_STARTED | — | — |
| G11 TG/探索/订阅 | NOT_STARTED | — | — |
| G12 15 页面 E2E | NOT_STARTED | — | — |
| G13 部署/性能/切换 | NOT_STARTED | — | — |

## G0 已产出

- `docs/baseline.md`
- `docs/api-parity.csv`（215 条路由初稿）
- `docs/frontend-api-map.csv`（223 条前端调用）
- `docs/schema-matrix.csv`（43 张表）
- `docs/feature-matrix.md`
- `docs/drive-capabilities.md`
- `docs/dependency-lock.md`
- `docs/G0-REPORT.md`

## 当前阻断

- 115driver 许可证 `NOASSERTION`，未选定可分发 Go SDK。
- 未编译/运行 Go SDK；未做真实 115 读写测试。
- 215 条 API 的 request/response/error/auth/csrf/side_effect 字段未逐条填写。
- 15 页面 E2E 快照未生成。
- 基线镜像 digest 未记录。
- Go 工具链版本未固定。

G0 通过前不得进入 G1 依赖实现，不得发布 Go 正式替代镜像。
