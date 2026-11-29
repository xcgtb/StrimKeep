# 依赖与许可证锁定（G0）

状态：G0 初稿。Go 依赖尚未进入 `go.mod/go.sum`，不得使用 `@latest`。

## 原版 Python 基线

固定来源：`backend/requirements.in`、`backend/requirements.lock`；Python 3.12。

| 依赖 | 锁定版本 | 用途 | 许可证 |
|---|---|---|---|
| fastapi | 0.161.1 | HTTP API | MIT |
| p115client | 0.0.9.7.2 | 115 客户端 | MIT（PyPI classifier） |
| p115cipher | 0.0.6 | 115 加密 | 待逐包核对 |
| p115oss | 0.1.2 | 115 OSS | 待逐包核对 |
| p115pickcode | 0.0.5.4 | PickCode | 待逐包核对 |
| sqlitetools | 0.1.3 | SQLite 工具 | 待逐包核对 |

完整锁定见 `backend/requirements.lock`；本文件不复制全部传递依赖。

## Go 候选依赖

| 依赖 | 候选固定版本 | 许可证 | 状态 |
|---|---|---|---|
| gin-gonic/gin | 待选 tag | MIT | 未编译 |
| modernc.org/sqlite | 待选 tag | BSD-3-Clause | 未编译 |
| pressly/goose | 待选 tag | 待核对 | 未编译 |
| golang.org/x/time | 待选 tag | BSD-3-Clause | 未编译 |
| golang.org/x/sync | 待选 tag | BSD-3-Clause | 未编译 |
| robfig/cron/v3 | 待选 tag | MIT | 未编译 |
| SheltonZhu/115driver | 待选 tag | `NOASSERTION` | **阻断** |
| OpenListTeam/115-sdk-go | 待选 tag | Apache-2.0 | 未编译 |
| gotd/td | 待选 tag | 待核对 | 未编译 |
| go-telegram/bot | 待选 tag | 待核对 | 未编译 |
| mmcdole/gofeed | 待选 tag | 待核对 | 未编译 |

## 规则

- 任何新依赖必须记录 tag/commit、LICENSE 原文、直接引用文件、审核人、兼容性、替代方案。
- `115driver` 在许可证澄清前不得分发；`OpenList` 仅参考行为，不复制 AGPL 代码。
- 生产镜像不依赖 Python；开发期 Python 仅用于 golden 对照。
- 本机尚未确认 Go 工具链版本；G1 前固定 Go 版本并写入本文件。
