# 115 能力探针与 Go SDK 审查

状态：G0 BLOCKED。没有选定 Go SDK tag、没有编译运行、没有真实 115 测试授权，因此所有 P0 能力均不能标记为已验证。

## 基线 Python 证据

基线使用 `p115client==0.0.9.7.2`（MIT），`p115cipher`、`p115oss`、`p115pickcode` 为其依赖。行为证据以 `backend/strimkeep/cloud115.py` 为准，不以 SDK README 能力表为准。

## 能力矩阵

| 能力 | 原版证据 | Go 候选 | 验收实验 | 状态 |
|---|---|---|---|---|
| Cookie / 扫码登录 | `main.py` 115 QR 路由；`cloud115.py` `qr_*` | 115driver / 115 Open SDK | 登录、取消、超时、切换账号、重启验证 | BLOCKED |
| 完整目录列表 / 祖先链 | `cloud115.py` 目录分页、`1053` | 115driver `List` 待编译验证 | 0/1/跨页、重复页、空中间页、计数变化、无权限；错误必须 `Complete=false` | BLOCKED |
| 创建 / 移动 / 改名 | `cloud115.py` mutators；`organizer.py` | 115driver mutators | 专用目录、响应丢失后回读、身份/父目录一致 | BLOCKED |
| 回收站 / 恢复 | `cloud115.py` 1185–1370 | 115driver recycle | 仅测试文件、查记录、恢复；不清空正式回收站 | BLOCKED |
| 分享读取 / 转存 | `cloud115.py` 1376–1413 | 115driver share | 多层目录、提取码错、部分成功、重复、超时核验 | BLOCKED |
| 分享直链 | `cloud115.py` 1430–1519 | 115driver link | UA、有效期、必需 headers；不承诺所有播放器 | BLOCKED |
| 自有直链 | `playaddr.py`、`cloud115.py` | 115driver link | PickCode/FID/SHA1/size、GET/HEAD、Range、过期 | BLOCKED |
| 离线提交 / 查询 | `cloud115.py` 603–636、`offline_api.py` | 115driver offline | Magnet/ED2K/HTTP 测试资源、重复、失败、未知、完成关联 | BLOCKED |
| 登录 / 风控分类 | `cloud115.py` 208–249、call/runtime | adapter 统一错误 | HTTP/业务/验证码/冷却/超时/确定不存在 | BLOCKED |
| 容量 / 签到 / 清理 | `Account.vue`、`cloud115.py` | 115driver account | 只读容量/签到；清理只 mock，真实不可逆需单独授权 | BLOCKED |

## 许可证与依赖阻断

| 依赖 | 许可证 | 结论 |
|---|---|---|
| `p115client` | MIT | 基线 Python 依赖，可用于开发期对照 |
| `SheltonZhu/115driver` | GitHub API 返回 `NOASSERTION` | **不得分发**，先核对目标 tag LICENSE 原文；未澄清前不能进入生产镜像 |
| `OpenListTeam/OpenList` | AGPL-3.0 | 只参考公开行为和协议，不复制代码到 MIT 项目 |
| `OpenListTeam/115-sdk-go` | Apache-2.0 | 可作为合法 Open API 候选，但仍需验证 Cookie 登录/扫码/接口覆盖 |
| `gin-gonic/gin` | MIT | 候选 |
| `modernc.org/sqlite` | BSD-3-Clause | 候选 |

## 阻断项

1. 未选定 115driver 或 115-sdk-go 的固定 tag/commit，未编译验证 context、transport、timeout、retry。
2. 115driver 许可证为 `NOASSERTION`，不能作为生产依赖。
3. 未取得真实 115 测试账号/目录授权；不得在正式账号做写测试。
4. 未验证 Python `p115client` 的 Cookie/扫码/错误码能否由 Go adapter 等价复现。
5. 未验证 115 风控、限流、直链 UA/有效期。

Gate 结论：**G0 未通过，不能进入 G2；G1 也只能在 mock adapter 范围内进行，不得发布正式替代镜像。**
