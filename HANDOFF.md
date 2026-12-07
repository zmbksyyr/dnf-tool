# 2026-12-03 三产品验收交接（v35）

本页保留 v35 停止时的版本、收据与缺口。2026-12-07 的 3.0.3 修复及交付见[发布审查](REVIEW-3.0.3.md)，操作步骤见[实测手册](docs/runbook.md)。

## 版本与入口

工作区为 `D:/cache/dnf`。四仓状态及当轮工具提交见 `x/dnf-tool/sessions/windows-account-v35/closeout.json`。

| 仓库 | 固定产品提交 | 接手阅读入口 |
|---|---|---|
| dnf-native | `d250c538338df3a19d352b42ff7f94ab90716ee9` | `AGENTS.md`、`docs/README.md`、`docs/knowledge.md`、`docs/validation.md` |
| dnf-gm | `2acb18dc45fa1fab784ddb6a817ea2b367af5f5f` | `docs/knowledge.md` 及现有使用/构建文档 |
| dnf-robot | `96752da015ec0e00eaec9b8b26474de370e240d3` | `AGENTS.md`、`doc/vm.md`、`doc/combat.md`、`doc/windows.md` |
| dnf-tool | `closeout.json` 记录的工具提交 | [进度索引](docs/archive/progress.md)、`catalog.json`、`coverage.json`、`issues.json` |

## 已停止的现场与恢复边界

- Windows 控制器、原 ELF 服务、robot、MySQL 均已正常停止；本轮停服耗时 47.884 秒。Linux 原服务、robot 和 MySQL 也已停止。
- 三个历史登录器均重新核对专属副本路径及原进程句柄后发送 WM_CLOSE，退出码均为 0，没有强杀。最终两端相关进程为空，3306/3307/8111/8112/10011/9222 无监听。依据见 `final-runtime.json`、`closeout-launchers.json`，不可将旧 PID 当成下一轮身份。
- 停服前 Web running=0、无附着 actor；原 Windows game 独立观察 UID17000000/17000001/17000015 均无 actor。本轮 UID17000000/CID1 账号、封停、地点及 GM 配置已独立恢复，ban_count=0。632 张业务基表的保存快照经修正后的 guard 离线核对通过；自然登录/游玩统计保留，资产、非目标、结构及计数器保持。
- Windows 保留 v34 明确生成的当前集成配置 Auto off/target0；完整旧 robot 目录和备份在 v34/v35 证据中，不应把普通 Restart 当 fresh 部署。本轮 `services.ini`、GM INI、环境配置保护记录仍保留。
- 历史全局恢复债务尚未全部处理：桥接/路由、CID21 坏库存、ItemInfo/资源索引、早期部署配置等按 `issues.json` 和原恢复记录接续。不能称整个环境已恢复原样；本次已关闭历史登录器。
- v34 Linux MySQL5.7 重启曾自然重算五张 InnoDB 表 next-ID（ENV-024），原行未变；不能声称计数器恢复到历史原值。不要仅为修正该记录重新启动数据库。

以下相对证据路径以 `D:/cache/dnf/x/dnf-tool/sessions/windows-account-v35/` 为基准。

## 本轮实际结果与证据

| 范围 | 真实结论 | 主要证据 |
|---|---|---|
| Windows 完整重新启动 | 同一控制器正常启动，33.723 秒；不是三项目全功能通过 | `operations/start-windows/child.json`；基准 `../windows/logs-before-20261203T124830867606Z.json` |
| native 四类实际日志来源 | 正式注册批次 PASS=1/FAIL=0/PENDING=0；init/stdout/stderr/MySQL 与 GUI 路径、原文对应 | `../../runs/20261203T124932-f5b7856a/result.json` 及其 `windows/native-live-log-sources/sources/facts.json` |
| robot 未确认上线反馈 | 同一真实页面由 pending 到 failed，错误文案可见；产品上线操作本身保持失败 | `account-cycle-sequential-browser/negative-online-result/web-action-result.json`；作业 3，accepted=1/confirmed=0/failed=0，约 75 秒后 failed |
| GM/robot 联合周期 | 正向上下线、封停后未确认失败、释放 actor、解封后正常上下线均实际完成，原 ELF 与 DB 独立对照；封停缺原服务明确拒绝原因，完整项仍缺证据 | `account-cycle-sequential-browser/facts.json` 的 observations/steps 及对应原输出 |
| 账号与数据恢复 | 账号/封停/地点/配置独立恢复通过；修正判据对原 before/after 离线复核通过 | `account-cycle-sequential-browser/restore-result/facts.json`、同一周期目录的 `data-guard-reviewed.json` |
| 原失败与限制 | 首次因固定 CDP 端口冲突在上线前失败；第二次周期完成，但原 guard 将同日聚合统计自然更新当异常，原返回码仍为 1。浏览器顺序交接与精确目标自然统计判据已修正，未重跑完整 live 周期 | 原件保留在 `account-cycle/`、`account-cycle-sequential-browser/`；离线复核不等于新 live PASS |
| 工具检查 | Windows 127 项：126 通过/1 Linux 专属跳过；Linux 127 全通过；清单 187 项/44 注册工具/71 批次有效 | `operations/closeout-checks-windows/`、`operations/closeout-checks-linux/`、`operations/closeout-validate/` |

总索引 `acceptance.json` 记录证据 SHA-256、工具源码、正式 run 与待验项。v34 对照为 `../windows-integration-v34/acceptance.json`。当时使用的联调包是 `x/dnf-tool/products/windows/packages/windows-integration-v34/`，运行副本为 `x/dnf-tool/sessions/windows/instance/`。[当轮工具、产物与用法](https://github.com/zmbksyyr/dnf-tool/blob/828e34a92741436ad9523289f1d5da787b3a6027/HANDOFF.md?plain=1#L45)

## 留给后续的验收缺口

| 项目/方向 | 仍需完成 |
|---|---|
| native | 辅助原 ELF exit1 语义与停止时点、Linux monitor 延迟退出（OBS-008）、运行中维护约束及其余适用业务；Windows 表现对照 Linux 原 ELF |
| GM | 封停原服务明确拒绝原因、其他管理功能真实效果、特殊附件、剩余 Windows 对照；离线字段通过不代表在线效果通过 |
| robot | Web 其余功能与页面本身、社交/交易/内核、真实 loading 暂停、重入保留、活动恢复后完整客户端同步；Windows 客户端实际走跑接敌/停步攻击及简单 HP/MP 规则对照 |
| 整体 | 历史全局恢复、尚未完整编排的工具、固定最终产品与工具版本后全部适用项完整复跑、最终正式交付包 |

切端前核对当前服务、实例与端口。Linux 按 Robot → 原服务 → 数据库停机。浏览器、GUI 和共享数据操作顺序执行。
