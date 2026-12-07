# DNF 三项目收尾交接

> 本文以下为 2026-12-03 的历史交接。当前用户已重新授权修复、调试与发布；2026-12-07 的问题、实测及 3.0.3 交付见 [本轮审查](REVIEW-3.0.3.md) 和 [实测手册](docs/runbook.md)。历史停止点与旧 PID 不适用于当前任务。

2026-12-03。用户已将当前任务改为“三个仓库收尾、准备交接；交接完成就结束 goal”。交接完成后停止推进，不自动启动下一验收批次。三个项目的全面验收和最终交付仍未完成。

## 版本与入口

工作区为 `D:/cache/dnf`，四个独立仓库位于 `src/`，均为 `main`。三个产品本次收尾没有源码修改；工具改动和本文本地提交，不推送。工具完整提交号、四仓库最终干净状态和本文哈希见外部 `x/dnf-tool/sessions/windows-account-v35/closeout.json`，避免在同一提交内自引用提交号。

| 仓库 | 固定产品提交 | 接手阅读入口 |
|---|---|---|
| dnf-native | `d250c538338df3a19d352b42ff7f94ab90716ee9` | `AGENTS.md`、`docs/README.md`、`docs/knowledge.md`、`docs/validation.md` |
| dnf-gm | `2acb18dc45fa1fab784ddb6a817ea2b367af5f5f` | `docs/knowledge.md` 及现有使用/构建文档 |
| dnf-robot | `96752da015ec0e00eaec9b8b26474de370e240d3` | `AGENTS.md`、`doc/vm.md`、`doc/combat.md`、`doc/windows.md` |
| dnf-tool | 以本文所在提交及外部收据为准 | 本文、`docs/archive/progress.md` 顶部 v35、`README.md`、`catalog.json`、`coverage.json`、`issues.json` |

桌面原 v30 计划保留为历史审阅稿，不能再按其中“下一步”自动执行；当前状态以本交接和 v35 为准。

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

本轮总索引为 `acceptance.json`，包含证据 SHA256、工具源码哈希、正式 run 引用及未完成项。私有快照、账号记录和环境配置留在外部本机目录，不纳入 Git。先前结果从 `docs/archive/progress.md` 追溯，v34 总索引为 `../windows-integration-v34/acceptance.json`。各批结果只适用于其记录的平台、版本和具体范围。

## 可复用资产及下次入口

在 `D:/cache/dnf/src/dnf-tool` 执行：

```powershell
python -B run.py validate
python -B run.py list
python -B -m unittest discover -s tests
```

这三个命令核对工具和清单，不是产品业务验收。注册批次通过 `python -B run.py run --batch <批次名> --profile windows` 调用，先读对应前置条件。清单数量和 79 个功能父项不代表完成率，planned/PENDING 不能算已通过。

当前 Windows 包为 `x/dnf-tool/products/windows/packages/windows-integration-v34/`，运行副本是 `x/dnf-tool/sessions/windows/instance/`，启动入口为包根 `DNF-Native.exe`。该包用于联调，未作“最终正式交付包”结论。工具启动命令为 `python -B tools/windows_session.py start --workspace D:/cache/dnf`，普通重启保持配置；只在安排继续后使用。不能重跑一次性 fresh 准备/注册脚本或重建现有数据库。

Windows robot exe SHA256 为 `2705fc895e0f265d3c929dd42be143101899f5ec6f6aa5d45d8c79d3468a76d3`，GM 为 `c27c0ff80148cc2dc332fe7efff5bc9d97b935fcee7adfa7860ef6f640b0ee78`，构建/打包收据位于 `x/dnf-tool/products/windows/`。Linux 基准为 WSL `dnf-linux` 中原 ELF，game SHA256 `da417c5e65918f655afcddb6edfdaf2fa1e77b2f208e5aa397f021fa23b79979`，PVF `c3dde22a8b19e5deff5c498533e0830d13fec5605e81adeda9373841e6e22dec`。

新增 `tools/robot_account_cycle.py` 直接调用已有 GM/Web/原 ELF/DB 工具，参数为 `--workspace`、`--server-platform`、`--uid`、`--cid`、`--observation-dir`。由 Windows 驱动，要求明确测试账号、手动模式、无在线或附着 actor、新外部输出目录及现有配置中的 Python 依赖路径。尚未注册完整一键批次；guard 修正后只有单元检查与旧真实快照复核，完整 live 重跑待安排。

`robot_web_session.py online-unconfirmed --uid <明确UID>` 专用于未确认上线的负向反馈，保持正向 online 判据；actor 释放、原服务/DB 对照和恢复仍由外层周期负责。

## 留给后续的验收缺口

| 项目/方向 | 仍需完成 |
|---|---|
| native | 辅助原 ELF exit1 语义与停止时点、Linux monitor 延迟退出（OBS-008）、运行中维护约束及其余适用业务；Windows 表现对照 Linux 原 ELF |
| GM | 封停原服务明确拒绝原因、其他管理功能真实效果、特殊附件、剩余 Windows 对照；离线字段通过不代表在线效果通过 |
| robot | Web 其余功能与页面本身、社交/交易/内核、真实 loading 暂停、重入保留、活动恢复后完整客户端同步；Windows 客户端实际走跑接敌/停步攻击及简单 HP/MP 规则对照 |
| 整体 | 历史全局恢复、尚未完整编排的工具、固定最终产品与工具版本后全部适用项完整复跑、最终正式交付包 |

后续先核对当前现场和恢复点，按共享前置合并多项观察，发现影响既有功能的真实问题并修复；新增功能、完整客户端仿真和无依据重构留在边界外。robot 目标仍是自然走/跑接敌、到位停步攻击及简单自有 HP/MP 损耗回复。

切端先确认当前端正常停止、共享端口释放，再启动另一端；Linux 停止顺序为 robot→原服务→数据库。GUI 焦点、固定 CDP 浏览器和共享数据操作顺序执行。命令超时先查原执行会话/句柄，不重复启动；两次没有新证据应换观察方法，不无限调试同一路径。所有新结论须新证据，不复用旧 PASS 或把离线分析写成新实测。
