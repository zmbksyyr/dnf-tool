# DNF 三产品全量验收实测手册（全新环境版）

适用产品为 dnf-native、dnf-gm、dnf-robot。第 5 节保留 145 个功能编号。一次验收的分母按本轮冻结的功能、平台和场景计算。Windows 客户端、GM 窗口和 Edge 可以连接不同服务端，证据按实际服务端记为 Windows Native 或原版 Linux。验证 Native 兼容性时，两端使用相同 ELF/PVF 和可比的配置、账号及初始数据。

### 源码与执行入口

| 项目 | 先读 | 实作定位 |
|---|---|---|
| dnf-native | [使用与构建](../../dnf-native/docs/README.md)、[架构](../../dnf-native/docs/architecture.md)、[验证记录](../../dnf-native/docs/validation.md) | [控制器](../../dnf-native/src/controller/controller_gui.cpp)、[服务管理](../../dnf-native/src/controller/service_processes.h)、[数据库维护](../../dnf-native/src/database/mysql_operations.h)、[登录器](../../dnf-native/src/login/main.c) |
| dnf-gm | [README](../../dnf-gm/README.md)、[DP2 桥接](../../dnf-gm/docs/bridge.md)、[回归说明](../../dnf-gm/tools/README.md) | [控件及页签](../../dnf-gm/src/ui.h)、[离线写入](../../dnf-gm/src/db.c)、[管理和备份](../../dnf-gm/src/db_admin.c)、[在线队列](../../dnf-gm/src/db_online.c) |
| dnf-robot | [快速上手](../../dnf-robot/doc/quickstart.md)、[Windows 接入](../../dnf-robot/doc/windows.md)、[战斗](../../dnf-robot/doc/combat.md) | [Web 路由](../../dnf-robot/internal/entry/webadmin/server.go)、[TCP 命令](../../dnf-robot/internal/entry/tcpapi/robot_commands.go)、[调度](../../dnf-robot/internal/scheduler/lifecycle.go) |
| dnf-tool | [交接](../HANDOFF.md)、[运行说明](../README.md) | [正式批次](../catalog.json)、[功能父项](../coverage.json)、[验收规模](../acceptance-profile.json)、[执行器](../dnf_tool/runner.py) |

## 0. 交付物与目录约定

工作区根为 `<ROOT>`（本地示例 `D:\cache\dnf`）。本轮产物放在源码目录外，示例 `<WORK> = <ROOT>\x\full-acceptance-YYYYMMDD`。

```text
<WORK>/
  inventory/features.json                    冻结功能、服务端平台、场景及必验检查
  inventory/status.json                      按 功能/平台/场景 记结论和证据路径
  evidence/B0/baseline.json                   版本、实例、夹具、进程端口及初始数据
  evidence/<ID>/<platform>/<scenario>/        facts.json、原始输出及必要截图
  runs/<run_id>/                             dnf-tool 运行收据、result.json、report.md
  FINAL.md                                   汇总、复跑和发布收据
```

`inventory/` 和 `FINAL.md` 为本手册的交付约定，可从运行收据和人工记录汇总。`dnf-tool` 的用例 ID 与第 5 节的编号各有粒度。在 `features.json` 中记录对应的工具用例 ID、它覆盖的检查以及剩余的人工场景。验证前冻结适用平台和计数口径，给每个必验场景初始状态 `planned`。同一个功能的不同模式或平台可以各有一条记录。

| JSON 状态 | 判据 |
|---|---|
| `pass` | 真实入口的全部必验检查都有有效证据，测试改动已读回恢复。定向修复时可引用仍适用的通过记录 |
| `fail` | 已完成观测且结果偏离预期，或已证实恢复失败。写实际值、错误和影响 |
| `blocked` | 缺夹具、环境或观测条件。记录阻塞阶段、实际现象和恢复情况 |
| `na` | 目标平台或模式有明确的不适用依据。记录接口或项目文档 |
| `planned` | 尚未执行 |

## 1. 环境准备

### 1.1 代码与构建

| 仓库 | 本地来源 | 构建入口 |
|---|---|---|
| dnf-native | `github.com/zmbksyyr/dnf-native` | 在仓库中执行 `python -B tools/bootstrap.py` 准备固定工具链，再执行 `python -B tools/build_all.py` |
| dnf-gm | `github.com/zmbksyyr/dnf-gm-c` | 独立构建用 `tools\build.bat`（Zig）。统一包由 Native 的 `tools/build_gm.py` 调用该仓库构建 |
| dnf-robot | `github.com/zmbksyyr/dnf-robot` | 统一包由 Native 的 `tools/build_robot.py` 从同级源码构建 `./cmd/robot`（Windows amd64、CGO 关闭）。Linux 构建及配置见项目快速上手 |
| dnf-tool | 同级工具仓库 | Python 3.10+ 执行 `python -B run.py validate`；依场景准备浏览器、工具驱动和对应服务端 |

在 Windows x64 准备 Git/LFS、Python 3.11+、Go（Robot 的 `go.mod` 声明 1.22）、Zig。验收环境另外记录本轮实际使用的开发工具版本。Native 两份 ZIP 须取得 Git LFS 实体，打包会核对基底哈希。使用本轮冻结的相邻 GM、Robot checkout，打包脚本从指定源码目录读取并记录实际提交。

从 `<ROOT>\src\dnf-native` 执行。将路径换成本轮目录，确保打包目标 `package` 尚不存在。

```powershell
$env:DNF_NATIVE_OUTPUT_ROOT = 'D:\cache\dnf\x\full-acceptance-YYYYMMDD'
python -B tools/bootstrap.py
python -B tools/build_all.py
```

`<PKG> = <WORK>\dnf-native-output\package`。保存同目录的 `package-receipt.json`、各构建收据、四个仓库的提交与工作树状态、构建时间和全部包文件 SHA-256。记录实际加载的原 ELF、PVF、Windows 版本与补丁、MySQL 版本以及显示分辨率/DPI。整轮验收和固定版本复跑使用同一包与资源。修复后产物身份变化时开新运行记录，并复测受影响的场景。

### 1.2 实例与基线

- 在 Native 点“+”创建空目录实例，例如 `<WORK>\instances\A`。创建成功后 MySQL 保持停止。发行包中的 `Script.pvf` 为 0 字节占位文件，首次启动前通过“功能 → 选择客户端”导入实际 PVF；不能将占位文件用于游戏启动。核对实例根目录下 `instance-setup.txt` 的种子 SHA-256、回导逐字节一致和正常停止记录。用既有实例复测时，先正常停服并保存完整冷副本，再打开副本。 [实例创建源码](../../dnf-native/src/controller/instance_setup.h)
- `services.ini`、`resources.ini` 及 `%LOCALAPPDATA%\DNF-Native\instances.ini` 按实际 BOM 读取。改 INI 时保留原编码，先记录原字节。游戏目录为 `<INST>\home\neople\game`。机器人日志、GM 配置与数据库备份按本轮实际路径记录。历史 jbz69 客户端 `Script.pvf` 为 232,274,613 B，本轮以实际 SHA-256 为准。
- Native 的数据库默认地址为 `127.0.0.1:3306`。3.0.2 的新建流程会创建示例游戏账号 `test`。检验空库时，在首次启动 Robot 前分别查询游戏账号表和角色表，并记录 Native 版本。`login.private.cnf` 是登录用连接，`client.private.cnf` 是实例专属维护连接。客户端登录器识别 `private_key.pem`，同步也兼容旧名 `privatekey.pem`。game 侧使用 `privatekey.pem` 和 `publickey.pem`。现有实例以自己的配置及配对密钥为准。
- 在“功能”启用 Robot 后，Native 才把它加入自动启动列表。首次启动通常生成 `<INST>\robot\conf\config.ini` 及宿主 profile，既有配置在普通重启时保留。核对实际 `[robot] config_dir`，其中 `[Robot] DfGameR`、`[Services] Root`、`RunScript`、数据库和端口均须属于本轮实例。Windows 以 Native 宿主 profile 管理服务，Linux 按独立部署配置。 [Robot 启动源码](../../dnf-native/src/controller/service_processes.h) · [Windows 接入约定](../../dnf-robot/doc/windows.md)
- `UID 17000000/CID 1/Lv 76/Job 3`、guard `17999999` 和可选客户端测试账号 `18000000` 是旧联调夹具。先查本轮数据，再准备等价夹具并记录实际 UID/CID、归属和初值。克隆、封停、改密、Cleanup 和 Purge 使用专用账号或可丢弃副本。桩字段和人工导入的夹具写入证据。

- 本机用 WSL 2 做 Linux 对照时，在已启用 WSL 和虚拟机平台且完成必要重启的 Windows 上运行 `wsl.exe --list --verbose`，核对专用发行版 `dnf-linux` 的版本为 2，再用 `uname -r` 和 `python3 --version` 确认实际运行环境。本轮 Windows 10 LTSC `19044.1288` 的打包版 WSL 3.0.5 返回 `WSL_E_OS_NOT_SUPPORTED`，改用 Windows 自带 WSL 与微软签名的 WSL 2 内核包，导入 Ubuntu 22.04 后通过。按本机 Windows build 选择安装方式，下载后核对哈希或签名。
- 从正在运行的 Windows 测试实例导出业务库，正常停服后导出应用账号。在 WSL 的独立目录准备原版 ELF/PVF 和同版本 MySQL，再初始化、启动 MySQL，恢复业务库与应用账号。游戏启动前核对登录状态，分别记录快照来源、过期测试会话的调整和 Linux 数据库 UUID。Linux 工具以 `/mnt/d/cache/dnf` 为本轮工作区，游戏副本位于 `/root/dnf-tool/game-root`。核对 ELF/PVF 哈希、16 个预期服务、game 本次初始化日志和实际协议。分别从 WSL 和 Windows 客户端所在主机执行 STUN UDP 探测，从 Windows 核对客户端及 GM 所用 TCP 端点。 [Linux 对照工具](../README.md)

- WSL 2 使用 NAT 且客户端在 Windows 时，若 game 的三处 `stun_ip` 发布 `127.0.0.1`，Windows 的 UDP 2311、2312、2313 都必须可用。可复用同版本 Native 的 x64 宿主单独启动原版 STUN，按 `services.ini` 的 `[stun]` 参数运行。在 Windows 实际探测五次响应及源端口后重新登录。Robot 的 `RobotConnectIp` 指向当前可达 WSL IPv4，Web 的 Party 兼容账号范围覆盖测试 Robot。2026-12-05 的现场中，早期 `c60803f` 和当前版均曾拒绝邀请，启用 Windows STUN 后真人 NAT 类型由 0 变为 2，`cde4684` 实际自动接受邀请并进入副本。参照 [Linux 对照工具](../README.md)。

基线 SQL 从所属 MySQL 执行。创建 Robot schema 或夹具前先核对表是否存在。以下用旧 UID/CID 举例，替换成实际目标。保留独立读回，避免将凭据、密码哈希或私钥放进共享报告。

```sql
SELECT @@server_uuid, @@port, @@version;
SELECT charac_no, m_id, lev, job, delete_flag, HEX(charac_name)
  FROM taiwan_cain.charac_info WHERE charac_no=1 AND m_id=17000000;
SELECT UID, accountname FROM d_taiwan.accounts WHERE UID=17000000;
SELECT login_status FROM taiwan_login.login_account_3 WHERE m_id=17000000;
SELECT COUNT(*) FROM information_schema.tables
  WHERE table_schema='d_starsky' AND table_name='robot_registry';
-- Robot 已创建 registry 后再查
SELECT uid FROM d_starsky.robot_registry ORDER BY uid;
```

### 1.3 入口清单

| 入口 | 路径或方式 |
|---|---|
| Native 控制器 | `<PKG>\DNF-Native.exe --instance <INST>`，显式选中后由界面启动数据库或服务 |
| GM | `<PKG>\resources\DNF_GM.exe`，接入本轮数据库 |
| MySQL 维护客户端 | `<PKG>\resources\mysql-control.exe mysql <INST> --defaults-file=client.private.cnf` |
| Robot Web | Native 新配置默认 `http://127.0.0.1:8112`，Web 口令见本轮实例的私有配置。既有实例核对实际监听 |
| 浏览器 | 独立 Edge 用户目录和空闲 CDP 端口。需要真实 UI 时优先使用 [现有浏览器驱动](../tools/browser_cdp.py) |
| 真实客户端 | 复制 `<ROOT>\x\clients\jbz69` 或本轮指定客户端。将包内 `resources\DNFLogin.exe` 放到副本的 `DNF.exe` 同目录，以覆盖独立登录器验收 |

### 1.4 启停与实例身份

1. 开局检查已有监听（默认 MySQL 3306、Robot API/Web 8111/8112、game 10011 以及本轮 CDP 端口）。核实所属进程、可执行路径与配置，使用本轮专属端口或在前一套栈正常关闭后接续。
2. B0 记录控制器、进程 PID 与创建时间，数据库启动后核对 UUID。B7 及后续整栈批次在启动前记录日志路径、大小和时间，game 就绪同时核对本次原版初始化日志和实际协议。已有会话若只是检测超时，先查当前控制器和服务身份，再决定是否需要重启。
3. 记录批次结束时本轮拥有的进程和监听。需要停服时使用控制器正常停服，核对退出码、正常停止标记和端口释放。异常退出和强制清理单独记结果。Linux 基准与 Windows Native 共用固定端口时顺序运行，留存各自基线。

## 2. 验收约定（五层证据）

| 层 | 证据 |
|---|---|
| 入口 | 实际按钮、菜单、热键或 HTTP 的目标、请求和反馈。要求 GUI 的场景保存真实 GUI 观察 |
| 内核 | 本次进程、actor、作业终态、原服务日志或协议响应 |
| 数据 | 通过目标 DB 或文件独立读回，记录修改前、操作后、恢复后数值或哈希 |
| 效果 | 游戏内列表、领取、角色位置、实际接收或重登后的持久状态，按功能选择 |
| 恢复 | 记录恢复命令或操作、目标与非目标读回、未决作业及残留。只读项记录操作范围和观察结果 |

示例仅代表 G-R-01 的离线子场景。等级操作还须核对关联经验、技能点及处罚记录，实际证据中记录完整变更面。

```json
{
  "feature": "G-R-01",
  "platform": "windows",
  "scenario": "offline-level-change",
  "target": {"uid": 17000000, "cid": 1},
  "checks": {"entry_executed": true, "level_match": true, "related_data_ok": true, "restored": true},
  "before": {"level": 76},
  "after": {"level": 80},
  "restored_value": {"level": 76},
  "status": "pass",
  "evidence": ["gm-action.json", "db-readback.json", "db-recovery.json"]
}
```

执行前给每个检查写预期。保存时间、产物身份及原始输出相对路径。只在完整检查覆盖后汇总功能结果。夹具准备和恢复可以共用，但要在每项证据中引用同一个收据及其覆盖范围。恢复前确认无派发中的作业、目标已离线，并核对当前值与本轮记录，避免覆盖并发变更。数据库快照至少覆盖目标行、关联记录和能证明范围的非目标行或指纹。

## 3. 批次总览

建议批次与第 5 节一一对应。表中“接续”表示前一批的局部证据需要补齐。

| 批次 | 前置状态和主要范围 | 接续 |
|---|---|---|
| B0 | 冻结版本、准备实例及证据目录、建立平台和夹具基线 | 所有批次引用 |
| B1 | 数据库 + GM。连接、角色搜索与离线写入、解除建角限制 | 在线写入在 B9，实际登录/建角在 B11 |
| B2 | 数据库 + GM。物品、邮件、封停、任务、活动定义、导出、克隆/副职业/VIP | 登录、客户端领取及在线任务在 B9/B11 |
| B3 | 数据库 + GM。页签、DPI、日志、清错误、作业进度与还原 | 还原用独立副本 |
| B4 | Native。独占实例；从全停开始执行创建、启停、IP、插件与指标 | 就绪和设置实际生效时启动对应服务 |
| B5 | Native。四类日志与数据库维护 | 复用有本轮日志基线的栈，维护会停服 |
| B6 | Native。客户端文件、PVF 编码、拍卖、键盘与布局 | 更换 PVF 先停服，市场操作使用专用副本 |
| B7 | 整栈 + Robot。鉴权、配置、密钥、Max、端口、脚本和诊断 | 明确本轮宿主与支持的服务控制 |
| B8 | 整栈 + Robot。上下线、移动、喊话、摊位、创建和删除、调度及恢复 | 对外可见效果在 B11，定向数据维护独占执行 |
| B9 | 整栈 + GM 在线桥接 + Robot。跨项目、泡点、活动及在线角色写入 | 延续 B1/B2 并引用客户端结果 |
| B10 | 整栈 + Edge。语言、表格筛选及选中计数 | 真实浏览器操作 |
| B11 | 整栈 + 真实客户端（按场景加 GM/Robot）。登录、宠物、时装、战斗、交易、邮件和队伍 | 人工观察绑定当轮帧和原始状态 |
| B12 | 整栈 + Robot。连续运行及停机恢复 | 600 秒基本轮，30–60 分钟扩展轮 |

## 4. 分批执行手册

### B0 基线与健康检查

1. 生成本轮产物及哈希。确认目标、运行帐号、时间和端口。建立证据文件夹并冻结清单。
2. 用 Native 创建或选择实例。按 1.2 记录初始化收据。仅启动数据库，查询实例 UUID、角色、登录、registry 等基线，保存到 `evidence/B0/baseline.json`。
3. 核对原文件、数据库基线和各批次前置。若更换平台、PVF 或夹具，记录其版本与原值。基线与场景不符时先修复夹具，记录实际结果后再继续。

### B1 GM 只连库

1. 从控制器启动数据库。GM 用实际登录连接试一次错误密码，再用正确密码连接。核对 SQL 检查反馈、断开与重连，并保存配置重开。选择匹配 PVF 与贴图包，验证资源加载前后真实名与 `#编号`。
2. 搜索角色编号或名称，核对 UID/CID 与在线列，等待角色卡和相关数据加载完成。选取已离线目标。字段失焦会提交写入，逐个操作并等待状态栏或确认框反馈。
3. 逐项记 before/after/restore。等级核对 `charac_info`、`charac_stat` 的等级/经验和关联记录。金币/复活币查 `taiwan_cain_2nd.inventory`，点券/赠送点券查 `taiwan_billing.cash_cera` / `cash_cera_point`，SP/TP 查 `skill` 的四组计数和已学技能，QP 查 `charac_quest_shop` 的实际计数及非目标字段。负重查 `charac_info.inven_weight`，槽位查 `charac_stat.add_slot_flag`，PVP 查 `pvp_result`。疲劳按当前实现核对 `charac_info` 与 `charac_stat` 的消耗、已用和额外字段及上限保留。改名用 `HEX(charac_name)` 记录原字节。账号金库同时查金额、容量和物品。
4. 边界场景要核对拒绝及数据保持，包含改名 20 字节、SP/TP 16 位、PVP 段位 0–37 和金币原游戏上限。解除建角限制核对 `d_taiwan.limit_create_character.count` 清为 0 且原行仍在，实际新建角色在 B11 补验。 [角色写入源码](../../dnf-gm/src/db.c) · [管理操作](../../dnf-gm/src/db_admin.c)

### B2 GM 物品、邮件、封停、任务、活动与备份

- **物品**。发放页用实际 PVF 中已有的道具，历史示例 3037 × 5，加入队列后确认“直接入包”。在物品页分别打开六容器，编辑数量等目标字段并整理。按槽位解码核对物品 ID、数量及非目标槽，保留全部实际改动容器的原始 blob 或行用于恢复。测试一项读取/写入失败时，核对同批已选容器的回滚。
- **邮件**。对明确 CID 发有唯一正文标记的邮件与附件，记录本轮 letter/postal ID、正文、归属、附件类型和数量。刷新核对列表，选择性删除后按实际字段核对软删除，并核对非目标邮件保持。客户端领取、重新进入后的库存和重复领取拒绝在 B11 补验。恢复只处理本轮记录，计数器如有变化如实记录。
- **封停、解封与改密**。用专属账号操作，查 `d_taiwan.member_punish_info` 的 UID、类型、起止和原因及 `accounts.password` 独立比较结果。分别验证刷新、全服和在线列表范围。仅恢复目标记录及原凭据，恢复材料留在私有目录。真正登录的拒绝与恢复在 B9/B11 补验。
- **任务**。角色页导出非空模板，保留原文件，再导入已知 PVF 任务的夹具。核对任务槽及 `clear_quest` / `quest_notify`，记录任务材料和其它槽。分别验证放弃连带材料、按任务补发、清空保留完成记录、初始化、模板往返、错误回滚与完美清除范围。在线“设为可交付”以及交付领奖转 B11。
- **活动定义**。从当前 schema 选未占用的字典编号，写入 `dnf_event_info`，核对重新加载及目标值后恢复。字典定义和原游戏有效编号是两个条件，在线启停用原游戏已注册的活动，见 B9。
- **备份与桥接**。分别从角色页备份整库、备份单角色，记录 SQL 规模、哈希、范围和工具给出的结果。整库默认写入 GM 副本的 `config\backup\db-*.sql`。由“关于”页桥接窗口导出 `dnf-gm-online.lua`、`gm-online.private.json`、`桥接说明.txt`。导出配置可能含数据库凭据，公开证据只保留脱敏记录。测试“清除配置并退出”使用独立 GM 副本。
- **克隆、副职业、VIP**。克隆记录来源及新 CID，校验关联表与选角数据同事务更新，结束使用副本恢复或经过目标预检的 CID 清理。副职业用匹配 PVF 核对经验上限，覆盖无副职业拒绝。VIP 检查 `d_taiwan.accounts.VIP` 列，存在时验证选中/取消和重载回显，缺列时记录对应 schema 阻塞。 [GM README](../../dnf-gm/README.md) · [DB 管理实现](../../dnf-gm/src/db_admin.c)

### B3 GM 页签、作业与还原

1. 切换 12 页，核对当前页签、角色卡、主要控件和启用状态。用 Tab 操作并验证模态、错误提示、DPI 和较小窗口。日志验证刷新、清空和新事件刷新。
2. 给清错误物品准备可重复的坏记录及有效对照，分别验证扫描、单角色和全服范围。全服清理用独立副本，记录遇错已提交数量及再扫描结果。没有打开对话框时保留入口动作反馈，区分环境观察受阻与已证实的入口失败。
3. 用足以看到进度的 SQL 作业检查取消、转后台及终态。整库还原停止游戏服务，选定本轮 SQL，只在独立实例上运行，核对预备份与业务数据、结构、非目标范围。单角色还原另外查离线、归属与关联表事务。整库 DDL / MyISAM 中断用预备份恢复；单一表 COUNT 只能作为辅助证据。 [GM 备份说明](../../dnf-gm/README.md)

### B4 Native 实例、服务、设置与指标

1. 验证新建、选择、记住最后实例、显式参数优先及独占锁。使用独立空目录验证非法名、非空目录、损坏 ZIP 和路径边界。删除时复核解析后的目标目录，验证取消、确认以及目录链接外部目标保持。记下失败后的 `instance.pending` 与维护日志。
2. 核对 7 列 19 项默认卡片及 MySQL 条，观察右键、双击、键盘、提示和刷新。依清单记录服务依赖，验证单服务结果与非目标进程保持。默认“整体启动”起 MySQL 和 16 个服务。启用 Robot 时单独记录新增服务。核对本次 game 初始化日志、端口和实际请求，重启用新日志，关闭窗口验证正常停服。单服务依赖场景记录实际错误与退出状态。
3. 变更 IP 前停止所有服务与数据库。比较所有受影响 cfg、非目标字节和持久化。启栈确认实际端点生效。DP2/Frida 与等级上限通过“应用并重启”测试正常重启 game，核对 Frida 依赖 DP2、其他服务保持及磁盘 ELF/角色数据范围。原配置备份见实例 `.mysql\runtime-settings-*`。
4. 观察 500 ms CPU 与工作集刷新，核对控制器及其子进程，记录 PID 和创建时间、失败显示 `--`、退出后的移出。四项兼容开关再结合 B6 的实际市场条件验证。 [控制器源码](../../dnf-native/src/controller/controller_gui.cpp) · [服务控制源码](../../dnf-native/src/controller/service_processes.h)

### B5 Native 日志与数据库

1. 比对控制台操作、当前服务、宿主诊断和 MySQL 四类日志。核对控件显示路径、实际文件原文、编码、过滤、跟随暂停与恢复。用受控日志验证追加、截短、替换及 256 KiB 尾部边界。实际四源另用本次启动记录与原输出对照。
2. 从 MySQL 条查看 UUID、依赖停服预览与维护结果。备份目标位于实例目录外，核对逆序停服、备份清单和结果。还原校验预备份、影子导入、一致性核对、目录切换、失败恢复。Native 维护结束保持停止，需要复核数据库或业务时按测试步骤再启动并读回。
3. 复核 B0 的种子回导与实例初始化。MySQL 5.7 重启可能重算部分 InnoDB 自增值，分别记录内容和计数器，标明差异来源。 [数据库维护源码](../../dnf-native/src/database/mysql_operations.h) · [现有观测入口](../tools/native_live_logs.py)

### B6 Native 客户端、PVF、拍卖与界面

1. 正常停服务，选择客户端副本导入 PVF 和密钥，比较哈希与真实配对，检查 `.mysql\client-sync-*` 备份。外部文件变动后核对两灯和重新同步。测试缺私钥的默认补齐，以及非法/冲突密钥拒绝时文件保持。登录器在副本验证默认值、错误凭据、签发、启动及游戏地址传递，实际进游戏在 B11。
   - 「修复客户端 PVF」与「重新同步」并列。选择受影响的原装 BIG5 客户端副本后，核对提示和修复按钮的可用状态。点击前记录客户端和实例的 PVF 哈希。退出游戏后点击，核对客户端目录中 `Script.pvf.before-*` 与原版 SHA-256 相同、新文件符合已验证修复版 SHA-256（从客户端原文件直接生成），并确认修复按钮置灰。运行中选择目录只更新关联并核对文件。停服时选择旧客户端会同步密钥，已修复实例保留修复版。实例仍用原版时，停服后用「重新同步」导入修复版。 [3.0.1 使用说明](../../dnf-native/docs/README.md)
2. 自动编码测试移除 `DNF_NATIVE_SCRIPT_ENCODING`。显式场景在 `[game]` 下一个连续 `envN` 中分别设 `GBK`、`BIG5`，用对应 PVF 验证加载。无效值场景检查新 game stderr 的拒绝原因。各轮恢复原 INI 和 PVF。
   - Windows 使用 `tests/test_pvf_templates.py` 核对仓库基底中测试用 PVF 的自动 BIG5，以及 `--pvf <jbz69 Script.pvf> --expect-encoding GBK` 的自动 GBK。核对原版加载器读回和宿主的 `source=auto` 日志，并记录两份 PVF 的哈希。
   - Linux 可在独立进程用 `tests/test_linux_pvf.py` 对同一 ELF 分别检查 BIG5 和 GBK。测试前准备该 ELF 所用的 i386 glibc 和共享库，为两轮指定不同输出目录。Linux 对照模块要求显式设置编码，省略或填入非法值会退出 126。记录这项平台差异，并按本轮冻结的判据给出结论。实际客户端装备和共享宠物仍按 B11 验证。 [Linux PVF 对照模块](../../dnf-native/docs/README.md#linux-pvf-对照模块)
3. 由 Native 维护时停用 Robot，启动控制器持有的数据库。依次核对兼容检查、重建并同步两套 UTF-8 iteminfo、恢复上版索引的 PVF 匹配门禁。分别在可丢弃副本验证四项红字操作的备份、影响范围和失败恢复。用数据库日期核对两市场本月与下月表，记录启动和运行中 15 分钟检查，各市场业务成交在 B11。
   - Windows 控制器负责缺表重建和 15 分钟检查。原版 Linux 对照可读回当前月和下月的表及其快照来源。若该部署没有控制器入口，在 N-A-05 记录不适用依据。 [月表维护实现](../../dnf-native/src/controller/monthly_tables.h)
4. 在窗口与功能弹窗验证不同尺寸和 DPI 下的完整布局及 Tab/方向键/回车/空格/Esc。由 Native 打开包内 GM，在 GM 内核对“关于”信息。 [客户端同步实现](../../dnf-native/src/controller/client_sync.h) · [PVF 编码实现](../../dnf-native/src/runtime/pvf.c) · [拍卖说明](../../dnf-native/docs/README.md)

### B7 Robot Web 基础

1. 确认 Native 已启用 Robot。整栈启动后核对本次 game 初始化、Robot 及 Web 协议。测试未认证 API 为 401，错误密码在登录页显示错误，正确表单返回 303 并发 cookie，跟随跳转后主页为 200。退出后重新验证 API 为 401。
2. 按真实 `robotsStatus` 回包核对 UID 集合、在线数、运行时长和刷新。独立保存 registry、登录状态和 actor 观察。端口检查对照本轮配置、监听所属 PID，不能用固定字符串替代实际端点核对。
3. 从 Auto 对话框核对启用、邮件通知、目标人数、喊话间隔与固定出生点，验证保存、拒绝非法值、热重载及常规 Robot 重启后的保持。跟随账号通过配置接口验证，见 R-K-04。Max 用 1–600 内合法值和 601 拒绝验证，在专用副本核对受影响 cfg、正常重启后应用及原值恢复。
4. 用 Key 检查 game/config 各自公私钥存在、配对以及对应默认身份，下载 ZIP 验证两份 PEM 和 401 门禁。证据保留文件名、匹配结果或公钥指纹，避免复制私钥内容。
5. 用 Script、Market、Party、Compat、Ports 和 Diagnostics 检查实际入口。Linux 的 Script 对话框核对提交结果、最近命令和提交时间，脚本退出码通过独立收据核对。Windows 按宿主 profile 验证控制和 Linux 脚本的禁用状态。Diagnostics 保存采集开始/停止、报告与 UI 对照，空采集及实战采集按各自要求记录。 [Robot Web 路由](../../dnf-robot/internal/entry/webadmin/server.go) · [平台约定](../../dnf-robot/doc/windows.md)

### B8 Robot 业务与维护

1. 手动业务前记录 Auto 设置，停 Auto 并等待 actor 到符合操作前置。Online 选明确 UID，核对本轮作业终态、角色 CID、原服务 actor、`login_status`。Logout 核对 actor 释放、DB 离线及可再次上线。异步作业取法见 6.2。
2. Move 划定实际起点、终点和区域，核对动作终态及坐标。报 actor 忙时核对调度、当前状态和地图。Shout 记录本地/世界唯一标记与发送数，实际客户端接收转 B11。用工具栏 Store 验证普通摊单个与批量结果，核对 `store_display_ack`、库存范围与收摊。用 Auto 调度验证分解摊，观察 `disjoint_active` 和 `store_disjoint_running`，独立核对分解角色的物品库存和普通摊商品记录，停用 Auto 后核对收摊。选已验证可摆摊的位置，避开村庄编号 7 及公会专用区域。遇 `store_err_0x3e` 记录游戏端实际村庄、区域和坐标，换到已验证位置作对照。 [摆摊区域规则](../../dnf-robot/internal/shared/area_policy.go) · [摆摊调度](../../dnf-robot/internal/scheduler/actor_runtime.go)
3. Create 使用本轮可丢弃 UID，保存分配结果、账号与 CID、选角槽、库存/技能及 registry。Cleanup 先对准确 UID 执行 `cleanupRobots` 预览（`force:false`），核对候选、保护和归属后才执行定向修改。`force:true` 无范围是整批清理入口。Purge 用 UI 解锁并核对 UID/CID，分别验证账号与单角色范围，保存非目标和 guard 对照。Cleanup/Purge 的后台完成以本轮日志和独立 DB 回读为准。
4. 补足与降载按冻结规模做阶梯变化，核对租约、actor、registry 和排空。用独立栈验证受控断线和恢复，平时停服走正常入口，故障轮单独记录注入条件、断线、租约释放、重入与最终恢复。恢复 Auto 及配置并清理本轮账号。 [账号生命周期实现](../../dnf-robot/internal/capability/robotlifecycle/lifecycle.go) · [调度实现](../../dnf-robot/internal/scheduler/lifecycle.go)

### B9 联动、在线写入、泡点与活动

- **X-01**。GM 封停专属账号，核对处罚行。让目标结束现有会话后重新登录，保存可判定的拒绝现象、Robot 作业终态和原服务证据。解封后重复同入口成功，并验证 actor、DB 及旧处罚记录恢复。封停的验证点是新的登录。若只有 Web 上线未确认，可记录 Web 负向反馈子场景。
- **X-02**。绑定同一实例、UID/CID 和采样时间，核对 Robot 在线与位置、原 game actor、DB 登录与保存的位置字段，GM 对照角色等级和资产，Native 对照所属服务、当前端点和就绪。区分运行时位置与已保存位置，离线后再核对持久值。
- **GM 在线操作**。在本轮实例按桥接说明备份、安装并正常重启，核对频道、近 5 秒心跳和对应版本队列。覆盖 B1 中支持在线的角色功能，观察队列回执、原游戏保存、客户端刷新与重登读回。等级先加载匹配 PVF。缺相应在线能力时验证明确拒绝。回执不确定时查账单、存档及未决队列后再操作。
- Windows Native 使用本机 MySQL 时，在实例的 `dp2/gm-online.private.json` 中将 `host` 设置为 `127.0.0.1`。LuaSQL 对 `localhost` 会尝试 Unix socket，本轮出现错误 `(97)`。更正后正常重启 game，再采样核对频道心跳更新。
- **G-L-01 泡点**。从专用账号集合验证仅在线、指定、全服含离线与停止。离线最小轮可用复活币 +3，按本轮有效间隔独立核对。在线使用桥接确认真实当前角色，点券看账单与游戏端刷新，物品选界面允许的范围。停止后等一个完整间隔再查无续发，恢复资产和配置。
- **G-E-01 活动启停**。选择原 game 已注册编号（当前上限 165）及有效参数，验证启用、按编号启动、停用和清空，保存 `dnf_event_log`、已注册在线频道的确认及实际效果。导出的脚本或字典行只覆盖各自入口。 [桥接部署、心跳和活动范围](../../dnf-gm/docs/bridge.md)

### B10 浏览器 UI

1. 使用本轮独立 Edge 用户目录及空闲 CDP 端口，记录实际会话、当前网址和页面语言。登录由登录表单完成。
2. 通过 `languageButton` 切换中文和英文，比较页面主要控件、表格及弹窗文案，刷新后按实际持久化规则观察。
3. 准备至少两条能区分的账号/角色，真实操作筛选、选中、全选、取消及刷新，核对当前范围、行数和实际选中计数。通过 UI 事件或人工操作复现，留存对应 DOM 或屏幕帧。 [浏览器验收入口](../tools/robot_web_session.py)

### B11 真实客户端

排查通关后重进闪退时，使用同一台服 BIG5 客户端、匹配 PVF 和角色，对照首房撤退后重进、单刷通关后重进及 Robot 组队通关后重进。按 F10 后若回到城镇，继续手动入图。核对真人客户端 PID、服务端第二次 `DungeonEnter`、首房实际加载、后续换房和客户端异常。需要核对 Robot 战斗帧时，从结算前开始抓取队伍 UDP 和中继 TCP，覆盖到第二次首房开始或客户端退出。

2026-12-06 用原装 BIG5 PVF 在单刷和组队时均复现闪退。五份客户端转储的原始读异常位于 `DNF.exe+0xf6985b`，调用栈包含 `drawCustomUI_Swordman`。原装 PVF 的该回调调用可选的 `drawTrainingroomMainUi`，在归档中只找到调用。3.0.1 的修复版在调用前检查函数是否存在。使用修复版时，Windows Native 和原版 Linux 均已实测台服客户端与 Robot 组队通关、按 F10 重新进图并继续换房战斗。 [BIG5 修复生成器](../../dnf-native/tools/big5_training_ui.py)

1. 用复制的客户端、包内独立登录器和匹配 PVF/密钥，核对登录所连 DB 和游戏服务器。登录、注册、选角和进城按实际画面执行。已有客户端助手可以尝试可复现的输入，输入后确认实际焦点、所属窗口与画面。早期合成输入失败是特定现场记录，真实场景也可手工操作并保存当轮观察。
2. N-C-05 的实际客户端验收使用台服繁体客户端和匹配的 BIG5 PVF，观察缺失视觉模板的装备行为和共享宠物脚本各条目语义。GBK 使用 B6 的服务端加载器和原函数夹具验证。G-C-06 记录实际悬停道具和发放队列增加，验证重复悬停去重。G-P-01/02、G-V-01 用独立合法实例核对在线列表、离线写入与重新登录后的状态。
3. 用同轮游戏过程补 G-B-03/G-B-05 的新旧凭据和建角结果、G-M-01 的邮件领取及 G-Q-02 的城镇可交付、交付领取及奖励。邮件关闭即时通知时，发出后重新登录同一角色检查邮件、领取及库存。开启 Robot 的 Auto 邮件通知后，另发一封唯一正文的邮件，在同一在线会话核对信封和附件。两轮都核对数据库记录、重复领取及重进持久化。
4. R-W-08、R-K-03..15 分场景执行。移动和跟随核对连续位置、方向与停步，喊话核对真人端两类接收，组队核对邀请/接受/准备/离队。进图、换房和回城要有真实 loading、房间和保存状态。换房时核对真人客户端画面中的 Robot 角色和入房位置，随后回到旧房再过同一扇门。记录实际客户端 `Script.pvf`、`GameSettings.toml` 的 SHA-256，以及 `mode` 和 `stop_dproto_handshake`。保留原配置测试。显式选择 `client_session.py prepare --fixonly` 时单独记录结果。记录所用压缩包中 `resources/robot.exe` 的 SHA-256 以及实际进程的可执行文件路径。战斗保留同 actor 的动作、HP/MP、技能与扣费证据，覆盖低 MP 回退、加载暂停、死亡/重入和不会重复扣费。拍卖、寄售、公会及邮件分别串起操作、服务端结果和重登持久化。

   分别测全队过门和允许队员独立过门的地图。先查当前 PVF 的副本定义。9562 的洛兰（ID 1）启用 `[individual map movement] 1`，洛兰深处（ID 2）无此项。双真人在同一份洛兰中先后过门，game 分别收到两名队员各自的换房请求（48），每次向双方广播 START_MAP（29），实际过门者报告加载完成（40）。修复前，当前 Robot 和 8 月 25 日 Robot 的 Windows 对照都只有队长请求换房，第二房看不到 Robot。12 月 7 日补齐个人换房请求并按消息末尾的座位确认本次加载后，9562 的独立副本已完成 (1,0) → (0,0) → (1,0) → (0,0)，三次均在真人端看到 Robot。抓包每次都有队长和 Robot 各自的 48 请求，Robot 分别晚约 12、12、18 毫秒。已清房的短格式也须解析实际过门座位。

   12 月 7 日原版 Linux 也使用同一份 9562 PVF（SHA-256 `fc88e293…66ed54f`）及 Robot `d6db4ec`，真人端完成 (0,0) → (1,0) → (0,0) → (1,0)，三次均可见 Robot。Linux 加载已有 PVF 兼容模块并显式选择 GBK，保留原 DP2；此为 PVF 解析条件，不是组队补丁。证据在工作区 `x/acceptance-fixes/field-retest/individual-door/linux-control/`。

   HP/MP 同时记录队长端的队友条和队员本人悬停血球、蓝球显示的当前值及满值。9562 副本用同一对角色改为双真人后，队员本人显示 3543/3544 HP，队长端的红条约占 84%。在相同职业和装备下，Robot 估算满值为 3412 HP、4026 MP，真人显示满值为 3544 HP、4080 MP。判断扣费和回复要记录实际数值随时间的变化。

   固定装备后再比较：12 月 7 日 Windows 副本的 UID17000000/CID1，受击 HP 1491 → 1477 → 1491，技能 MP 801 → 785 → 801，均在下一秒恢复；另一次技能为 801 → 789 → 801。同次前后解压装备槽和技能数据相同。连续客户端画面及事件在 `x/acceptance-fixes/field-retest/resources-observe/`；这不表示已完整复刻真人客户端满值公式。启动装备修复现只更改异常槽位，正常耐久、强化和附魔保留；不得把不同装备快照的满值差异当作战斗扣费。
5. 人工观察记观察人、时间、目标、帧或日志路径及结论。截图黑屏先核对所属窗口和当前前台，再换用桌面采样。偶发输入或画面问题保留原证据，按对应子场景记阻塞。 [客户端辅助](../tools/client_session.py) · [连续采样](../tools/client_observe.py) · [Robot 战斗说明](../../dnf-robot/doc/combat.md)

拍卖挂单已落库而客户端搜不到时，记录挂单 ID、数量、售价、拍卖进程 PID 和搜索条件。Market 的「拍卖保护」（DP2 修复）处理 game 的搜索响应，「拍卖内存补丁」处理运行中的拍卖进程的等级和锻造限制。若同一条件仍搜不到，在独立副本先备份两个市场的库存和 ItemInfo，执行「ItemInfo」同步并重启两市场，再执行「保存并重建」重启金币拍卖并补货。两个操作都会清理相应的系统挂单。核对新进程、挂单和实际搜索结果。2026-12-05 原版 Linux 实测按此流程恢复材料分类搜索，500 件材料连续两笔一口价成交并扣款。随后核对邮箱、实际附件入包和重登持久化。

若金币拍卖在启动时报告 `Fail to RegistItem() from DB`，先核对金币、点券和 Robot 导出的 `iteminfo.dat` 哈希，并将存量挂单的物品 ID 与当前 PVF 和金币物品索引比对。2026-12-07 的现场里，三份索引一致，核对的 51,310 笔挂单没有缺失 ID。独立副本清空金币两张库存表后可以启动，但有库存时也曾启动成功。用相同配置、相同挂单和相同搜索条件对照。需要清库存时，暂停自动补货，分别备份并试还原金币库的 `auction_main` 和 `auction_system_main`，只处理受影响的市场。

金币拍卖恢复就绪后，若已在线的客户端仍显示“拍卖行暂时关闭”，完整退出客户端并重新登录，再按同一分类搜索。12 月 7 日 Windows 副本保有 51,291 笔旧单时启动失败；暂停补货并备份、试还原两张金币库存表后清空，重启并补货。重新登录后，消耗品分类显示 17,807 笔，实际购买 1,000 张宠物换名卡，扣除 240,000 金币。成交挂单消失，买家的邮件记录含对应物品和数量。测试结束后还原旧库存并核对两表校验值，撤销测试扣款和邮件。

金币已扣、买家附件已落库且重登后邮箱仍为空时，在原版 Linux DNF 70 的 Robot 网页打开「兼容 → 邮箱清理」，保存并确认当前 game PID 的状态为启用，再重新登录同一角色后领取。该开关处理邮箱游标异常。普通邮件如需即时可见，在 Auto 开启邮件通知。

### B12 连续运行

按当前 `acceptance-profile.json` 的 600 秒做基本轮，另保留原手册 3 个 Robot、30–60 分钟的扩展轮。开始前冻结在线目标、观察窗口和资源阈值。每 60 秒记录 registry、在线与 actor 数、重连、断线原因及进程内存，记录采样区间和负载。结论覆盖预定在线数、异常掉线/卡死、资源趋势及停止后的回收、租约与账号恢复。 [规模配置](../acceptance-profile.json)


## 5. 全量清单（145 项）

功能编号沿用原手册。建议批次为主要入口，跨平台、在线、客户端和错误分支按第 3–4 节接续。

### native

| ID | 功能 | 入口 | 预期 | 建议批次 |
|---|---|---|---|---|
| N-I-01 | 新建实例 | 控制台“+” | 校验ZIP/资源→解压→初始化库→导入种子并核对→自动选中；失败保留 instance.pending | B4 |
| N-I-02 | 打开与选择既有实例 | 实例列表/--instance | 读取 services.ini，记住最后选择，--instance 优先，不自动启动服务 | B4 |
| N-I-03 | 删除实例 | ⋯→删除当前实例 | 确认后删除整个实例目录；取消保留；目录链接不递归删除外部目标 | B4 |
| N-I-04 | 路径与资源边界 | 新建/选择 | 缺资源、非空目录、损坏 ZIP 拒绝；长路径走短名或明确拒绝 | B4 |
| N-I-05 | 实例维护菜单 | ⋯ 菜单 | 初始化、删除、维护日志入口可用且反馈明确 | B4 |
| N-S-01 | 整体启动 | 整体启动 | 数据库+默认16服务启动；game 显示等待应用初始化→应用已初始化 | B4 |
| N-S-02 | 整体停止 | 整体停止 | 逆序正常停止，保留真实退出码，进程与端口清空 | B4 |
| N-S-03 | 单服务启动/停止/重启 | 服务行按钮/右键 | 仅影响所选服务；重启重新等待就绪 | B4 |
| N-S-04 | 服务卡片交互 | 7列19项卡片 | 单击选中、双击日志、方向键行列移动、悬停显示用途 | B4 |
| N-S-05 | 服务右键菜单 | 右键 | 启动所选/停止所选/检查资源三个动作可用 | B4 |
| N-S-06 | 就绪状态判定 | 启动后 | 只读本次启动日志；重启重新等待，不复用旧日志 | B4 |
| N-S-07 | 检查资源 | 顶部/右键 | 资源检查、服务元数据、就绪状态写入主日志 | B4 |
| N-S-08 | 关闭窗口正常停服 | 窗口关闭 | 正常停止本窗口持有的服务与数据库 | B4 |
| N-P-01 | 服务IP修改 | 功能窗口/IP | 须先停全部服务与数据库；非法值拒绝且无写入；失败回滚 | B4 |
| N-P-02 | IP持久化与生效 | 重启 | 配置保存、重启后端点生效且可连接 | B4 |
| N-G-01 | DP2开关 | 功能窗口 | 停 game 后应用；配置与重启生效 | B4 |
| N-G-02 | Frida开关 | 功能窗口 | 依赖 DP2；停 game 后应用并重启生效 | B4 |
| N-G-03 | 等级上限 | 功能窗口 | 50..100 选择，应用并重启；仅改执行内存，磁盘角色不改 | B4 |
| N-G-04 | 兼容设置 | 功能窗口 | 扩展等级检索、锻造兼容、DP2搜索保护、PVF变化自动检查四项保存生效 | B4 |
| N-L-01 | 日志标签切换 | 日志区 | 控制台/当前服务/宿主诊断/MySQL 四源切换正确 | B5 |
| N-L-02 | 日志文件选择 | 日志文件下拉 | 应用日志/stdout/stderr/目录选择与内容对应 | B5 |
| N-L-03 | 编码切换 | 编码下拉 | 自动/UTF-8/936/950/949 显示正确 | B5 |
| N-L-04 | 过滤与跟随 | 过滤框/跟随 | 关键字过滤、清空恢复、跟随、滚轮、上翻暂停保留位置 | B5 |
| N-L-05 | 追加/截断/轮转/尾部上限 | 日志区 | 追加、截断、同路径替换、256KiB 尾部有界 | B5 |
| N-M-01 | CPU与内存汇总 | 标题栏 | 500ms 汇总控制台与子进程，按创建时间防 PID 复用 | B4 |
| N-M-02 | 指标失败与进程移出 | 标题栏 | 读取失败显示 --；退出进程下次刷新移出 | B4 |
| N-D-01 | 备份 | 数据库/备份 | 先逆序停服再备份；目录须在实例外；生成清单 | B5 |
| N-D-02 | 还原 | 数据库/还原 | 预备份、影子导入、一致性核对、切换、失败恢复 | B5 |
| N-D-03 | 数据库详情与正常停启 | 数据库条/详情 | UUID、逆序停服预览、维护结果可见；正常停启 | B5 |
| N-D-04 | 初始化与种子导入 | 新建实例 | 建库、账号、种子逐字节核对 | B5 |
| N-C-01 | 选择客户端导入PVF与密钥 | 功能→选择客户端 | 运行时允许选择客户端并只记关联；停服后导入 PVF 与配对密钥，先备份，冲突报错 | B6 |
| N-C-02 | 重新同步与两盏灯 | 功能窗口 | 重新同步；SHA-256 与密钥配对两灯随文件变化复查 | B6 |
| N-C-03 | 登录器与密钥导出 | resources/DNFLogin.exe | 新实例无预置游戏账号或角色；玩家注册后登录；GAME_SERVER_IP 传递；密钥导出配对 | B6 |
| N-C-04 | PVF 编码选择 | 启动/PVF加载 | Windows 自动识别 GBK/BIG5 并允许显式覆盖。Linux 显式指定编码，省略或无效值退出 126。核对真实加载结果 | B6 |
| N-C-05 | PVF兼容语义 | 战斗/装备 | 缺失视觉模板按数据语义兼容；共享宠物编号保留 | B11 |
| N-A-01 | 检查兼容性 | 功能→拍卖 | 显示 PVF 哈希/编码/范围/待处理/订单/均价冲突 | B6 |
| N-A-02 | 重建并同步两套iteminfo | 功能→索引维护 | UTF-8 拆分重建并同步，已有订单保留 | B6 |
| N-A-03 | 恢复上一版索引 | 索引维护 | 要求记录的 PVF 与当前一致；旧索引不得冒充 | B6 |
| N-A-04 | 四项数据维护 | 红字按钮 | 清理不兼容订单、清空在售、清空均价、重置拍卖库；先备份，失败回滚 | B6 |
| N-A-05 | 月表维护 | 启动/运行中 | 按数据库日期准备当月与下月；15分钟核对；缺失建表 | B6 |
| N-U-01 | 布局/DPI/缩放 | 窗口 | 多尺寸与缩放可用，无控件裁切 | B6 |
| N-U-02 | 键盘操作 | Tab/方向/回车/空格/Esc | 焦点切换、选择、执行、开关、取消正确 | B6 |
| N-U-03 | 打开包内 GM | Native 菜单 → GM | 启动包内 GM，从 GM 核对关于信息 | B6 |
| N-U-04 | 标题栏与状态栏 | 窗口 | 标题、状态、实例信息一致，关闭重开恢复 | B6 |

### GM

| ID | 功能 | 入口 | 预期 | 建议批次 |
|---|---|---|---|---|
| G-C-01 | 连接数据库 | 工具栏连接 | 主机/端口/账号/口令连接成功；错误明确 | B1 |
| G-C-02 | 断开与重连 | 工具栏 | 断开清理会话；重连恢复查询能力 | B1 |
| G-C-03 | 搜索角色 | 搜索框/按钮 | 按编号或名称查询，保留条件，显示在线状态 | B1 |
| G-C-04 | 连接配置持久化 | 工具栏 | 成功连接后配置随退出保存，重启保留；当前工具栏无独立保存/放弃按钮 | B1 |
| G-C-05 | 选择PVF与贴图包 | 工具栏 | 已加载显示真实物品名；未加载显示 #编号 | B1 |
| G-C-06 | 连续取码 | 默认开启/热键 | 读悬停物品编号并入发放队列，不重复 | B11 |
| G-C-07 | 作业与进度 | 模态进度窗 | 取消、后台、完成、错误反馈正确 | B3 |
| G-C-08 | 关于与桥接导出 | 关于 → 桥接 | 导出脚本、配置与说明 | B2 |
| G-R-01 | 等级设置 | 角色页 | 在线/离线；+10；经验按目标等级起始值；技能点边界拒绝 | B1 |
| G-R-02 | 职业/觉醒 | 角色页 | 离线修改，幂等确认，未知值不清零 | B1 |
| G-R-03 | 金币 | 角色页 | 在线队列；超上限拒绝不截断；快捷增加按实际余额 | B1 |
| G-R-04 | 复活币 | 角色页 | 离线直接设置接受 1..2147483647，输入 0 保留原余额，超限和加额溢出均拒绝 | B1 |
| G-R-05 | 点券/赠送点券 | 角色页 | v6 队列，账单余额+刷新确认；单项保留另一项 | B1 |
| G-R-06 | SP/TP | 角色页 | 0..65535；四组计数；保留已学技能 | B1 |
| G-R-07 | QP | 角色页 | 0..2147483647；保留已购属性与次数 | B1 |
| G-R-08 | 疲劳 | 角色页 | 在线补满并清除 used；保留上限与额外资格 | B1 |
| G-R-09 | PVP段位 | 角色页 | 0..37；胜场/胜点非负；其余战绩保留 | B1 |
| G-R-10 | 改名 | 角色页 | ≤20 字节；锁登录与角色；回读失败回滚 | B1 |
| G-R-11 | 克隆角色 | 角色页 | 固定源角色；角色+关联+列表同事务；失败回滚 | B2 |
| G-R-12 | 装备栏扩展槽 | 角色页 | 开启两个扩展槽，保留支援兵 | B1 |
| G-R-13 | 装备等级 | 角色页 | 按 lev_max；在线/离线；保留支援兵 | B1 |
| G-R-14 | 负重上限 | 角色页 | 固定 99999999；只改负重字段 | B1 |
| G-R-15 | 副职业满级 | 角色页 | 离线；按副职业表取上限；失败回滚 | B2 |
| G-R-16 | 账号金库金额 | 角色页 | 离线；锁登录/角色/金库；回读金额与容量 | B1 |
| G-I-01 | 六容器编辑 | 物品页 | 物品栏/穿戴/宠物/仓库/珠宝/账号金库一起提交；回读失败全回滚 | B2 |
| G-I-02 | 查询与批量发放 | 物品页 | 按编号/名称查询；批量发放到队列/直接入包 | B2 |
| G-I-03 | 清错误物品 | 物品页 | 单角色/全服；离线核对；遇错即停并报数量 | B3 |
| G-I-04 | 整理背包 | 物品页 | 保留快捷栏并按分区前移；穿戴与宠物固定槽禁止整理并置灰；非目标不变 | B2 |
| G-I-05 | 物品字段编辑 | 物品页 | 数量/耐久/强化/锻造/封装/封印/增幅/宝珠/异界/原始字节 | B2 |
| G-M-01 | 发送邮件 | 邮件页 | 正文、普通附件、宠物及时装读回。关闭即时通知时核对重登可见，开启后核对同一在线会话可见 | B2 |
| G-M-02 | 邮件列表与删除 | 邮件页 | 删除所选/全部/全服；范围与权限正确 | B2 |
| G-P-01 | 宠物编辑与清理 | 宠物页 | 续期/删除/清错误记录；离线写入门禁 | B11 |
| G-P-02 | 宠物饱食度 | 宠物页 | 满饱食写入并回读，非目标不变 | B11 |
| G-V-01 | 时装编辑与清理 | 装扮页 | 续期/删除/显示隐藏；离线写入门禁 | B11 |
| G-Q-01 | 放弃任务 | 任务页 | 放弃与清材料同事务，失败回滚 | B2 |
| G-Q-02 | 设为可交付 | 任务页 | 在线城镇可交付；游戏内交付领取 | B11 |
| G-Q-03 | 补发材料 | 任务页 | 按任务补材料，回读确认 | B2 |
| G-Q-04 | 清空与初始化 | 任务页 | 清空保留已完成；初始化按规则 | B2 |
| G-Q-05 | 任务模板导入/导出 | 任务页 | 非空模板往返；错误回滚 | B2 |
| G-Q-06 | 完美清除 | 任务页 | 清除角色任务及相关记录，范围与回滚正确 | B2 |
| G-E-01 | 活动启停 | 活动页 | 启用/按编号启用/停用/清空 | B9 |
| G-E-02 | 活动定义 | 活动页 | 新增定义与配置保存生效 | B2 |
| G-B-01 | 账号封停 | 封停页 | 封停后登录被拒；明确拒绝原因或可判定现象 | B2 |
| G-B-02 | 解除封停 | 封停页 | 解封后正常登录 | B2 |
| G-B-03 | 重置密码 | 封停页 | 原凭据拒绝、新凭据接受；可恢复 | B2 |
| G-B-04 | 封停列表 | 封停页 | 刷新/加载全服/加载在线，范围正确 | B2 |
| G-B-05 | 解除建角限制 | 角色页账号组 | 目标账号建角计数清零并可建角，原行和其他账号保持 | B1 |
| G-L-01 | 泡点发放 | 泡点页 | 按间隔发复活币/D点/D币/物品，核对仅在线、指定与全服的适用奖励、停止及记录 | B9 |
| G-L-02 | GM日志页 | 日志页 | 刷新/清空日志、桥接状态、导出桥接文件、清除配置并退出 | B3 |
| G-U-01 | 页签与卡片 | 主窗口 | 12 页签切换、角色卡、状态栏、工具栏 | B3 |
| G-U-02 | 交互与缩放 | 主窗口 | 模态/进度/Tab/错误提示/缩放/DPI | B3 |
| G-D-01 | 整库与单角色导出 | 数据库维护 | 导出 SQL 与收据；范围正确 | B2 |
| G-D-02 | 还原 | 数据库维护 | 还原前自动整库备份；离线/归属/回滚 | B3 |
| G-D-03 | 桥接与清理菜单 | 数据库维护 | 导出桥接文件；清除配置并退出 | B2 |
| G-R-17 | VIP 标记 | 角色页 VIP 勾选 | 勾选/取消写入 d_taiwan.accounts.VIP，回读一致 | B2 |

### Robot

| ID | 功能 | 入口 | 预期 | 建议批次 |
|---|---|---|---|---|
| R-W-01 | 登录与鉴权 | /login | 登录成功；未认证 401；退出登录 | B7 |
| R-W-02 | 首页账号表 | / | 账号列表、在线数、运行时长、自动刷新 | B7 |
| R-W-03 | Auto 设置 | Auto 对话框 | 启用、邮件通知、目标人数、喊话间隔与固定出生点保存并生效 | B7 |
| R-W-04 | Online | Online 对话框 | 选中/按数量上线；异步终态确认 | B8 |
| R-W-05 | Move | 工具栏 | 选中目标移动并确认终态 | B8 |
| R-W-06 | Shout | 工具栏 | 本地/世界喊话，模板与计数正确 | B8 |
| R-W-07 | Store | 工具栏 Store、Auto | Store 普通摊及批量，Auto 分解摊，核对库存和状态 | B8 |
| R-W-08 | Leave guild | 工具栏 | 退会成功、服务器清理、可重入 | B11 |
| R-W-09 | Logout | 工具栏 | 定向下线，actor 释放，DB 离线 | B8 |
| R-W-10 | Cleanup | 对话框 | 清理残留会话/进程/记录，范围正确 | B8 |
| R-W-11 | Key | 对话框 | 下载默认密钥；释放/配对/401 拒绝 | B7 |
| R-W-12 | Max | 对话框 | max_user_num 写入所有 cfg；重启生效 | B7 |
| R-W-13 | Script | 对话框 | Linux 核对提交、最近命令、提交时间和独立退出收据。Windows 核对脚本禁用状态 | B7 |
| R-W-14 | Market | 对话框 | 双拍卖设置/重建/状态与端口 | B7 |
| R-W-15 | Party | 对话框 | 组队兼容设置与 Party 诊断 | B7 |
| R-W-16 | Compat | 头部 | 兼容性检查结果与建议 | B7 |
| R-W-17 | Ports | 头部 | 端口列表/探测/占用提示 | B7 |
| R-W-18 | Diagnostics | 头部 | 开始/停止/分析采集，报告逐字一致 | B7 |
| R-W-19 | Purge | 头部 | 解锁、按 UID/CID 删除，精确范围 | B8 |
| R-W-20 | 语言切换 | 头部 | 中英切换覆盖主要文案 | B10 |
| R-W-21 | 创建账号与角色 | `createRobots` API | 新账号/角色、基础属性、库存/技能、选角槽位 | B8 |
| R-W-22 | 角色选择 | 账号表 | 单选、全选、选中计数、刷新 | B10 |
| R-K-01 | 补足 | 调度 | 目标数不足时自动补位，租约与 actor 一致 | B8 |
| R-K-02 | 降载与排空 | 调度 | 降低目标后有序下线并排空 | B8 |
| R-K-03 | 移动与停步 | Web/内核 | 九宫格方向、分段推进、到位停步 | B11 |
| R-K-04 | 跟随账号 | Web/内核 | 按账号最近角色村庄选区，跨区到达 | B11 |
| R-K-05 | 喊话 | Web/内核 | 本地+世界频道唯一标记 | B11 |
| R-K-06 | 邀请/接受/准备/离队 | Web/内核 | 真实组队流程与状态同步 | B11 |
| R-K-07 | 进图/换房/回城 | 内核 | 真实 loading 与房间切换，资源保留 | B11 |
| R-K-08 | 走跑接敌与停步攻击 | 内核 | >120px 跑 240，近处走 120；停步攻击 | B11 |
| R-K-09 | 技能与MP扣费 | 内核 | 按已学等级扣费；不足退普攻；重传不重复扣 | B11 |
| R-K-10 | 受击/HP损耗/回复 | 内核 | 200ms 前摇、1500/750ms 节奏；每秒回复不超上限 | B11 |
| R-K-11 | 加载/活动/死亡/重入 | 内核 | 加载暂停、安静房间继续逐秒回复；HP0 不自动复活；重入保留 | B11 |
| R-K-12 | 拍卖成交 | 内核/数据 | 上架→成交→扣价→领取→重进持久化 | B11 |
| R-K-13 | 金币寄售 | 内核/数据 | 等级门槛拒绝/成交/领取 | B11 |
| R-K-14 | 公会加入/退出 | 内核 | 加入、退会、服务器清理、重入 | B11 |
| R-K-15 | 邮件通知与领取 | 内核 | 即时通知开启后在线可见，关闭时重登可见。两轮核对领取与重进持久化 | B11 |
| R-K-16 | 检测/释放/下载 | 内核 | 四份运行密钥与源码内嵌一致；释放与配对 | B7 |
| R-K-17 | 持久化与热重载 | 配置 | 保存、重载、重启保持；非法值拒绝 | B7 |
| R-K-18 | 端口/服务控制 | Web API | game 端口、端点、服务端口探测与重启 | B7 |
| R-K-19 | 崩溃与断线恢复 | 内核 | 进程退出、断线重连、租约回收、可重入 | B8 |
| R-M-01 | 残留清理 | Cleanup | 清理本批残留，原名单保持 | B8 |
| R-M-02 | 精确定向删除 | Purge | 按 UID/CID 精确删除，原数据不受影响 | B8 |
| R-M-03 | 连续运行 | 整栈 + Robot | 600 秒基本轮及扩展轮，核对在线数、掉线、卡死、资源趋势与恢复 | B12 |

### 跨项目

| ID | 功能 | 入口 | 预期 | 建议批次 |
|---|---|---|---|---|
| X-01 | GM 封停对 Robot 重新登录的影响 | GM 封停 → Robot Web | 封停后重新登录可判定被拒，解封后重新上线成功 | B9 |
| X-02 | 三方状态一致 | GM/Robot/Native | Native 确认实例与服务就绪，Robot 和原 game 核对角色状态，GM 和 DB 核对角色及资产 | B9 |

## 6. 控件 / 接口速查

### 6.1 GM 页签与控件基址

页签顺序（`IDC_TAB=190`，第 0..11 个）：

| index | 页 | 控件基址 |
|---|---|---|
| 0 | 物品 | 1001 起 |
| 1 | 查询 | 1101 起 |
| 2 | 发放 | 1201 起 |
| 3 | 邮件 | 1301 起 |
| 4 | 宠物 | 1401 起 |
| 5 | 时装 | 1501 起 |
| 6 | 任务 | 1601 起 |
| 7 | 活动 | 1701 起 |
| 8 | 角色 | 1801 起 |
| 9 | 泡点 | 1901 起 |
| 10 | 封停 | 2001 起 |
| 11 | 关于/日志 | 2101 起 |

控件编号以当前构建源码中的枚举为准。常用 ID 如下。
- 角色页：1801 名字、1802 等级、1803 职业、1804 觉醒、1805 金币、1806 复活币、1807 点券、1808 D点、1809 账号金库、1810 段位、1811 胜场、1812 胜点、1813 满SP、1814 满QP、1815 无限负重、1816 左右槽、1817 取消装备等级、1818 副职业满级、1819 补满疲劳、1820 一键刷图、1821 清除处罚、1822 清任务、1823 备份整库、1824 还原、1825 备份角色、1826 解除建角、1827 清错误物品、1828 克隆、1850 VIP、1851 导出任务模版、1852 导入任务模版；
- 物品页：1001 子容器、1002 列表、1003 编辑、1004 清除所选、1005 全部清除、1006 信息、1007 清错误、1008 整理；编辑弹窗 4001+（4003 数量）；
- 发放页：1201 编号、1202 数量、1211 加入队列、1212 队列、1215 邮件发放、1216 直接入包；
- 邮件页：1301 列表、1302 删除所选、1308 附件 ID、1310 正文、1311 发送、1320 刷新；
- 宠物页：1401 列表、1404 满饱食、1405 续期、1406 删除、1409 清错误；
- 时装页：1501 列表、1502 显示/隐藏、1503 续期、1504 删除；
- 任务页：1601 列表、1603 清空、1605 放弃、1606 设为可交付、1607 补发材料、1608 完美清除、1609 初始化；
- 活动页：1711 编号、1712 天数、1714 定义编号、1715 名称、1716 说明、1717 新增定义、1719 按编号启用；
- 泡点页：1904 启用、1905 间隔、1906 目标、1909 复活币、1910 D点、1911 D币、1914 应用；
- 封停页：2001 列表、2002 角色、2003 类型、2004 时长、2005 原因、2006 封停、2007 解封、2008 刷新、2010 新密码、2011 重置密码；
- 日志页：2101 文本、2102 刷新、2103 清空、2106 桥接；
- 清错误对话框：6000 列表、6002 清除全部、6003 重新扫描；
- 桥接对话框：6102 导出桥接文件；
- 文件对话框：`#32770`，文件名 Edit 常见 id=1148，确定 IDOK=1。

> 确认框可能与主窗口同标题“DNF GM 工具”。按所属 GM 进程、所有者与 `#32770` 确认窗口，再检查提示内容和按钮。 [控件声明](../../dnf-gm/src/ui.h) · [角色页控件](../../dnf-gm/src/ui_char.c)

### 6.2 Robot HTTP

- `POST /login` 提交表单字段 `password`，成功后保存会话 cookie。用同一会话调用 `POST /api/call`，JSON 请求体为 `{"command":"robotsStatus","payload":{}}`。退出后同 cookie 访问应被拒，收据省略 cookie 内容。 [鉴权实现](../../dnf-robot/internal/entry/webadmin/auth.go)
- 调用先查 HTTP 状态、外层及业务层 `ok`，再解析业务体。页面的 `resultOf` 使用 `result.result`，缺少时读取 `result`。常用命令为 `robotsStatus`、`systemStatus`、`autoStatus`、`robotConfigGet`、`robotConfigUpdate`、`autoStart`、`autoStop`、`marketStatus`、`partyDebugStatus` 和 `keypairStatus`。 [Web 代理](../../dnf-robot/internal/entry/webadmin/robot_proxy.go) · [页面调用](../../dnf-robot/internal/entry/webadmin/assets/app.js)
- `robotsOnlineAsync`、`robotsStoreAsync`、`robotsLogoutAsync` 和 `robotsLeaveGuildAsync` 返回 `operation.id` 时，通过 `operationStatus` 按该 ID 查 `done` / `failed`、错误和 `requested/accepted/confirmed/failed` 计数，再核对 actor、DB 或客户端结果。`queued`、`running` 表示提交或仍在处理。超时先按 UID/CID 和最近日志核对，避免重发同一变更。
- `robotsMove`、`robotsShout`、`createRobots`、`cleanupRobots` 属于独立业务入口。`cleanupRobotsAsync`、`dangerousDeleteAsync` 按当前实现只返回队列状态，验收用本轮日志、目标范围与 DB 读回。Purge 由 `dangerousDeleteUnlock` 颁发一次性 token，随后提交明确 `mode:"uid"` 或 `mode:"cid"` 和对应目标。 [命令实现](../../dnf-robot/internal/entry/tcpapi/robot_commands.go) · [异步实现](../../dnf-robot/internal/entry/tcpapi/async.go) · [Purge 实现](../../dnf-robot/internal/entry/tcpapi/dangerous_delete_commands.go)
- 独立路由包括 `/api/game-port`、`/api/game-endpoint`、`/api/service-ports`、`/api/max-user`、`/api/compat`、`/api/diagnostics`、`/api/keypair-download`、`/api/server-script`、`/api/monitor-service`、`/api/relay-service`、`/api/party-compat`、`/api/restart-robot`。按对应处理器核对方法、结果及平台限制。 [路由注册](../../dnf-robot/internal/entry/webadmin/server.go)

### 6.3 现有工具与收据

从 `<ROOT>\src\dnf-tool` 运行以下命令。

```powershell
python -B run.py validate
python -B run.py list
python -B run.py run --batch native-live-log-sources --profile windows
```

最后一条要求已有本轮运行的 Native 栈、真实启动前的日志基准和工具所需的会话状态。默认输出为 `<ROOT>\x\dnf-tool\runs\<run_id>`。使用 `--output` 时，将自建目录放在 `<ROOT>\x\dnf-tool` 下，以满足联调工具对观测目录的限制。可重复使用 `--case <工具用例ID>` 或 `--profile`。以 `result.json` 的平台结果、原始输出和 `report.md` 为准。执行器退出码 0 表示已选范围通过，1 有失败，2 为参数或配置错误，3 有待执行/未齐证据。双平台用例只运行其一时，另一端为 `NOT_RUN`，逐平台核对后再汇总。`--profile windows` 指工具驱动环境时，部分 `linux-*` 批次连接的是 Linux 游戏端。 [执行器](../dnf_tool/runner.py)

| 手册场景 | 已注册批次 | 使用条件和范围 |
|---|---|---|
| B4 布局和指标 | `native-layout-regress`、`native-metrics-regress` | 检查本轮 Windows GUI、窗口尺寸、服务卡与指标 |
| B5 日志 | `native-log-viewer-regress`、`native-live-log-sources` | 前者使用受控文件，后者要求真实启动基准和运行中的实例 |
| B5 数据库维护、B6 客户端导入 | `native-database-regress`、`native-client-regress` | 分别按批次使用专用测试副本 |
| B2 桥接导出、B9 在线复活币 | `linux-gm-bridge-export`、`linux-gm-online-coin-cycle` | Windows GM 连接 Linux，在线轮需要实际 DP2 能力、客户端与角色夹具 |
| B7 鉴权与页面、B8 调度 | `linux-web-smoke`、`linux-scheduler-cycle` | Windows 浏览器驱动 Linux，调度按其规模和独占前置 |
| B11 连续取码 | `linux-gm-grab-live` | 需要在线客户端和对应物品，先读批次夹具 |
| B5/B8/B9 综合 | `windows-integration-live` | 逐项查看已登记和 planned 范围，引用每项事实 |

正式注册名及前置以 `catalog.json` 和 README 为准。`full` 含所有已登记工具项及 planned 条目。工具输出 `PENDING` 时，按实际情况记手册的 `planned` 或 `blocked`。人工观察用例保存当轮证据并引用到 `inventory/status.json`。 [批次清单](../catalog.json) · [工具说明](../README.md)

## 7. 现场排查与恢复

| 现象 | 核对动作 |
|---|---|
| GM 点击后数据库未变化 | 核对所属窗口、活跃页签、控件 ID、焦点或确认框。角色字段会在失焦时提交，继续查状态栏、当前 UID/CID、数据加载和在线门禁 |
| GM 角色卡显示 0 或列表为空 | 独立读回角色与关联表，确认加载作业是否结束、必要表/记录是否存在。记录缺失或实际查询错误，再判定环境或功能结果 |
| 数据库写入后客户端仍是旧值 | 核对在线身份、桥接频道/版本、存档回执及重登结果。交易、邮件和泡点先核对是否已到账 |
| Robot 配置或数据指向历史实例 | 比较 `services.ini`、Robot config/profile、进程目录、数据库 UUID 和实际地址，再恢复或纠正副本配置 |
| Robot 作业显示运行中或已排队 | 保留请求、当前状态和时间。查同作业 ID，Cleanup/Purge 核对新日志与目标数据。核实终态后再重试 |
| game 有端口但界面仍在等待 | 用本次日志基准核对原版初始化，补真实协议。按实际本轮 PID 排查，不复用旧日志 |
| 浏览器观察失败或端口占用 | 核对 CDP 所属进程及独立配置；按可复用的会话确认方式接续，避免重复起栈 |
| 客户端截图黑屏或点击无效果 | 确认当前窗口、焦点、DPI 与物理坐标；可改用桌面画面或人工操作，并保存实际输入前后帧 |
| 恢复后行数据相同，自增值不同 | 比较前后快照、当前 MySQL 版本、重启时间和精确受影响表，单独记录自增或自然统计差异 |

## 8. 收尾与发布

1. 停止泡点和 Auto，等待后台作业结算，清理本轮专用账号、文件和配置。核对数据库、角色/actor、进程及端口恢复。保留未恢复项、现场和来源。
2. 全新基线验收按冻结的功能、平台和场景汇总 `inventory/status.json` 和 `FINAL.md`，在同一包上完成固定版本复跑。已有基线的定向修复沿用有效的通过记录，对未结异常和改动直接影响的功能补验证。记录两轮产物、判据、实测证据及差异，逐项说明状态。
3. 达到发布条件并进入发布步骤后，按 Native 项目约定整理 `<ROOT>\src\DNF-Native-<版本>\`。根层为 `DNF-Native.exe` 和 `resources/`，内含双宿主、MySQL 控制器、Robot、GM、独立登录器、两份 ZIP 和 `resources.ini`。使用当前打包产物及其收据核对文件名、大小、SHA-256，构建与验收收据留在外部目录。默认交付目录，另有要求再生成发布压缩包。涉及 Git 的发布记录实际分支、提交和推送结果。 [发布布局](../../dnf-native/AGENTS.md) · [现有打包脚本](../../dnf-native/tools/build_instance_package.py)

## 9. 历史交接

- 原手册记录 `113 PASS / 31 BLOCKED / 1 NA / 0 FAIL`，是原有 145 项汇总。旧稿同时标注 237 个平台验证点。当前工作区未找到对应的逐点清单，本轮按实际冻结的矩阵统计。
- 2026-12-03 的 dnf-tool v35 交接记录了真实 Windows 启动、四类日志、GM/Robot 账号联动与恢复。联合封停缺少原服务可判定的拒绝原因，且修正后的完整周期尚待实跑；交接项不能直接填入本轮通过栏。Windows 联调实例和历史证据的路径见交接文档，应按本机实际文件确认。 [交接记录](../HANDOFF.md) · [历史进度](archive/progress.md)

---

## 附录：工具与批次使用细节

> 合并自 `README.md`（2026-12 治理）。原 README 的逐工具说明保留在此，便于与批次手册对照。

# dnf-tool

当前已按用户要求收尾交接；入口为 [HANDOFF.md](../HANDOFF.md) 和 `docs/archive/progress.md` 顶部 v35。服务已停止，三个项目全面验收仍未完成；以下批次用法供以后安排继续时复用。

`python -B tools/windows_session.py confirm --workspace <工作区>` 只确认已经存在的同一控制器、初始化原game、已启用robot及协议就绪，不启动或重启进程，供启动观察失败后接续。`start` 为每次真实启动保存日志大小/时间基准；`python -B run.py run --batch native-live-log-sources --profile windows` 复用当前运行，核对真实 init/stdout/stderr/MySQL 来源、GUI路径及原文。旧会话可显式调用 `native_live_logs.py --workspace <工作区> --log-baseline <真实启动前基准JSON> --observation-dir <新目录>`；没有启动前基准时拒绝借旧日志通过。

`python -B tools/windows_town_observe.py --workspace <工作区> --uid <账号UID>` 通过当前原生宿主的只读进程句柄，复用 Linux 原 ELF 的用户映射解析器；核对当前控制器、初始化game、宿主路径、原ELF哈希及进程身份，可加 `--samples 20 --interval .2` 有界采样。只证明实际actor/位置等状态，不代替自然度或客户端观察。v34合并四类日志、GM离线五字段双服务端实际写入恢复及Windows单一假人Web上下线，索引为 `sessions/windows-integration-v34/acceptance.json`。整栈正常退出语义仍有缺口，完整新轮联合编排仍planned。

Linux `start-db` 支持已正常停止的现有数据库，同时拒绝当前仍有精确exe/config进程，停止也核实原进程消失。原MySQL5.7重启可能把仅ALTER保留的InnoDB自增值重算为现存MAX(id)+1；基线要记录实际值，不能把行数据不变写成计数器完全恢复。

`tools/town_motion_observe.py --workspace <工作区> --observation <本轮原ELF样本JSON> --uid <假人UID> --player-uid <真人UID> --player-cid <真人CID> --output <新JSON>` 可重复指定假人，核对完整同actor样本、真实方向/位移及随后停步、真人位置保持；可加 `--before <切换前JSON> --village <村庄> --area <区域>` 关联180秒内同game/actor的异区到达。只分析指定证据，不执行新live，也不自动证明自然度或跟随配置因果。v33共用真实Auto窗口、两假人与一真人，已观察既有账号村庄跟随及停步、UID17000000自动闲逛、关闭Auto后的完整排空；自适应策略会覆盖隐藏摊位概率，UID17000001后段真实摆摊不算闲逛通过。资产/配置恢复及具体结果见`sessions/robot-follow-v33/acceptance.json`；`linux-robot-auto-town-follow-live`完整新轮编排仍planned，父项及Windows服务端另验。

`python -B run.py run --batch native-ip-linux-quest-template --profile windows` 共用停止Windows源实例和当前Linux服务，顺序验native停止状态服务IP及GM非空任务模板。native仅复制真实19份cfg及auto.cnf标记，拒绝四种无效值、57处地址写入/其他字节保持、12份原件备份、同值无额外修改、重开保持和正常退出；不启动服务或数据库，不代替运行中拒绝/失败回滚/启动后的网络生效。GM真实导出/导入及触发写入失败回滚，`gm_guarded_regress.py --verify-table <schema.table>` 可为其他场景增加整表行/列指纹；本批两张任务表与既有角色/库存/账目/邮件/结构/触发器及INI均须恢复。两个单独批次为`native-ip-settings-regress`和`linux-gm-quest-template-regress`；native实际原ELF日志源留到Windows切端批次。

`tools/party_low_mp_observe.py --workspace <工作区> --pcap <本轮抓包> --uid <假人UID> --peer <真人UID> --actor <8位引用> --started-at <有限输入开始ISO时间> --finished-at <结束ISO时间> --skill <技能号> --output <新JSON>` 复用CRC解析器，关联同actor/方向的近期可靠MP0、同可靠帧零速度普通攻击及输入结束后的付费技能/状态。输入区间最多60秒，MP先序最多2秒，结束后观察15秒；去重并拒绝冲突重传、序号倒退、正MP穿插、错误归属、未知速度或缺施法恢复。只分析指定证据；有怪、技能开启和候选、实际命中及恢复须另有当轮事实。v31有限人工MP0实战具体结果见`sessions/robot-low-mp-v31/acceptance.json`，不冒充自然耗尽；`linux-robot-low-mp-fallback-live`完整新轮编排仍planned。服务端State5或仅type27可出现在选图准备阶段，真实入房须核对新有怪room及type29/type30；加载暂停、重入和完整客户端同步另验。

`python -B run.py run --batch native-log-viewer-regress --profile windows` 在真实native查看器验证自动UTF8和显式UTF8/GBK/Big5/韩文、切源、追加/截短/替换、256KiB有界末尾及暂停/恢复跟随。只复制清单和小日志文件，不复制数据库或启动服务；核对实际构建身份、原数据及清单保持、正常退出。受控文件测试不能代替原ELF/stdout/stderr/MySQL实际日志来源或整个日志父项。

`tools/inventory_attachment.py --workspace <工作区> --before <原库存.bin> --received <保存后库存.bin> --restored <恢复后独立读回.bin> --item-id <普通物品> --quantity <数量> --output <新JSON>` 分析本轮原始库存，数量按61字节槽的offset7读取，拒绝原本已有、原槽非空、错误类型、缺少/多份及意外数量，核对恢复仅清除本批新增槽并保留其他当前字节。只做离线证据分析，不写数据库，不证明GM发送、客户端领取或新一轮live验收。Linux普通附件v30已实际领取/重入/重复拒绝并独立恢复；`linux-gm-mail-attachment-claim-live`完整编排仍planned，特殊附件和Windows服务端另验。客户端辅助新增`hover`动作，只移动鼠标，沿用所属窗口、坐标和焦点/遮挡检查。

`tools/party_resource_observe.py --workspace <工作区> --pcap <本轮抓包> --debug-status <本轮Party停止收据> --uid <UID> --max-hp <上限> --max-mp <上限> --output <新JSON>` 关联真实type29/type30原包与CRC校验后的可靠HP/MP对，核对同actor在换房前与开始后首对非满值保持。拒绝满值、缺通知/资源对、旧时段、错误actor和冲突重传。仅分析指定证据，不执行新的live验收，也不证明加载暂停、重入或客户端完整接收。具体项`ROBOT-LINUX-RESOURCE-ROOM-RETAIN-LIVE-001`及`linux-robot-resource-room-retention-live`编排仍planned；v29实测索引`sessions/client-startup-v29/acceptance.json`，以后新一轮仍需实际场景与恢复。

客户端黑色启动画面可在核实同一所属进程/当前画面后，使用现有`client_session.py key --key 0x1b`正常按一次Esc，随后重新观察。v29同一进程由此出现服务器页并实际进城/副本；不推断视频或驱动根因，不自动循环按键，不依据观察超时重复启动。进入副本应按当前界面操作：v29洛兰点击即开始入场，回访已清房间的type29→30仅282ms，日志落盘后再暂停客户端已太迟，不能据此声称真实加载暂停回复通过。

`python -B run.py run --batch native-layout-linux-key --profile windows` 复用停止的 Windows 专属实例及当前 Linux 服务，依次验 native 三组尺寸/DPI 布局、全部卡片命中/详情、功能窗口和实际日志过滤，以及 robot 真实 RSA 弹窗和默认密钥下载。两个单独批次为 `native-layout-regress`、`linux-key-download`。下载由实际页面按钮完成，匿名请求须为401，ZIP两份PEM与当前运行产物源码内嵌文件逐字节一致；ZIP仅存外部 `private-download`，运行中四份密钥和服务身份前后保持。DPI消息只验证布局；日志编码/轮转、密钥释放/错误配对及游戏入场另验。此合批不启动游戏服务、不重建数据副本。

逐步积累三个 DNF 项目的验收清单、工具和批次，供日后快速整体验收。Python 3.10+；默认只用标准库，少数工具按需惰性导入 `pymysql`（数据库核对）与 `Pillow`（截图观察），缺依赖时只影响对应工具。

当前已接入环境/来源盘点、资源身份、robot 源码测试与完整 Windows 构建；产品运行功能逐项接入中。环境检查、源码测试和构建通过均不代表产品功能验收通过。

## 使用

`linux-gm-password-cycle` 批次验真实 GM 重置密码与原登录器认证。使用专用离线账号17000060/CID41，先在进程环境提供 `DNF_TOOL_GAME_PASSWORD`，执行 `python -B run.py run --batch linux-gm-password-cycle --profile windows`。工具会验证原凭据、真实选择角色并确认重置、验证旧拒新收、独立恢复账号/非目标/封停/INI，再验新拒旧收；启动的客户端均正常关闭。随机新密码只经进程环境传递；失败保留原记录并恢复，恢复不足不能通过。此项只证明凭据认证，不代表原游戏成功入场或账号封停有效。

`gm_account_session.py` 提供同一明确 UID/CID 的 prepare/password/ban/unban/inspect/restore，原行和配置只存外部私有恢复点，具体 GM 操作另存事实；`client_login_probe.py` 观察原登录器的真实决定和所属客户端进程，明确不自动判游戏入场。新密码通过指定环境变量传入。`robot_web_session.py logout --uid <UID>` 可正常释放上线未完成但仍附着的指定 actor；需要作业完成与目标实际释放同时成立，便于联调失败后的复用收尾。

GM账号批次明确拥有真实登录造成的地点变化时，可在 `restore` 加 `--restore-character-location`，只恢复本轮prepare保存的village/village_prev，并独立核对角色其他当前字段指纹保持。未保存地点的旧恢复点会明确拒绝。`linux-account-login-cycle-live` 将封停、解封和未确认任务反馈列为同场景三项，自动组合仍planned；已有Linux实测索引`sessions/robot-async-v27/acceptance.json`，不能用旧收据给新一轮补通过。

副本走跑观察可用 `tools/client_observe.py --key 0x27 --double-tap`（同时传 workspace、server-platform、observation-dir 及有限 samples/interval），短按松开再按住方向；仍遵守所属窗口、焦点和五秒输入上限。它只采集真实帧，不自动判动作自然度。

`python -B tools/party_relay_observe.py --workspace <工作区> --pcap <本轮抓包> --output <新JSON路径>` 解析本轮 relay TCP command4/5，以及12/13/20/25的HP、MP、受击结果和技能扣费后MP。支持 classic PCAP 的 Ethernet/Linux cooked IPv4，输入输出都在 `x/dnf-tool`，最多64MiB；可靠帧按长度拆包，TCP空洞、冲突重传、截断及CRC错误均拒绝。资源长度、目标引用和有符号HP按真实报文读取，负MP拒绝；应用层可靠重传保留，不能把同一帧的重传当成重复扣费。结果只证明收到的动作/资源字段，需结合本轮实际画面、内核及业务效果；处理旧pcap不算新一轮实战，显式夹具输入也不等于自然战斗触发。

`native-timezone-regress`批次复用已核验32/64位宿主，实际运行打包glibc时间原语，以Windows API及WSL Linux libc对照五个显式时区和必要转换边界，不修改系统时区、不占游戏端口。它不代替原游戏日志、数据库及客户端时间表现；缺架构、时区、完整样本或实际宿主来源不匹配均拒绝通过。

`linux-robot-run-approach-live` 是具体走跑/停步攻击的观察批次，目前保留 planned/PENDING。Linux代表两房审阅索引为 `sessions/linux/combat-v21/acceptance.json`；缺MP、零HP等资源必要实战及Windows目标另验，不以代表场景替代父项全部通过。

`python -B run.py run --batch independent-native-gm-controls --profile windows` 共享已停止的 Windows 源实例和当前 Linux 数据库/PVF，串行完成 native 资源指标与 GM 连续取码控制三个具体项。native 使用随机端口独立副本，七阶段实际显示与 Windows 独立计数器比较，含真实 MySQL 和受控 32/64 位 ELF 负载、无关进程排除、停止与重启；不代替原游戏兼容业务或时区验收。GM 验缺省开启、复选框和后台热键，要求所有测试账号离线；复用全表恢复核对，`gm_guarded_regress.py --preserve-config` 先保存 INI，原值等价才恢复原字节，有未预期的值变化则拒绝覆盖。真实物品悬停取码及 Windows 服务端对照另验。

`linux-gm-grab-live` 补真实物品取码：原账号17000015/CID21已入城，800x600默认位置背包打开，首格武器27600可见，DB库存第9槽仍为该物品。复用`gm_grab_cycle.py`参数化指定账号/角色/槽/编号/相对坐标；先清悬停再启动默认轮询的GM，8秒静默、真实builtin取码/回填/整行入队、2秒去重全部pass，独立核对账号资产、INI原字节和窗口层级恢复。与全员离线的GM控制批次按前置依次执行，不能直接合成同一在线状态。早期诊断堆候选误作悬停及启动前提前入队的原skip/fail均保留；GM测试改读实际builtin槽，未改产品取码逻辑。

在 `src/dnf-tool` 下执行，Windows 作为双端编排入口，Linux 通过 WSL `dnf-linux` 执行：

```powershell
python -B run.py list
python -B run.py validate
python -B run.py run --batch environment --jobs 2
python -B run.py run --batch discovery --profile windows
python -B run.py run --batch source-baseline --jobs 2
python -B run.py run --batch build --profile windows
python -B run.py run --batch windows-ui-smoke --profile windows
python -B run.py run --batch gm-functional-regress --profile windows
python -B run.py run --batch linux-gm-data-regress --profile windows
python -B run.py run --batch linux-gm-ui-regress --profile windows
python -B run.py run --batch linux-gm-management-regress --profile windows
python -B run.py run --batch linux-input-market-regress --profile windows
python -B run.py run --batch linux-gm-grant-resource-regress --jobs 2
python -B run.py run --batch linux-gm-grant-mail-regress --profile windows
python -B run.py run --batch robot-resource-boundaries --jobs 2
python -B run.py run --batch linux-scheduler-cycle --profile windows
python -B run.py run --batch linux-gm-input-queue-quest-regress --profile windows
python -B run.py run --batch linux-market-status --profile windows
python -B run.py run --batch linux-market-iteminfo --profile windows
python -B run.py run --batch native-independent-regress --profile windows
python -B run.py run --batch native-client-regress --profile windows
python -B run.py run --batch linux-gm-bubble-regress --profile windows
python -B run.py run --batch native-client-linux-bubble-regress --profile windows
python -B run.py run --batch linux-gm-connection-encoding-regress --profile windows
python -B run.py run --batch linux-gm-connection-regress --profile windows
python -B run.py run --case GM-LINUX-CONNECTION-SERIAL-REG-001 --profile windows
python -B run.py run --batch linux-gm-encoding-regress --profile windows
python -B run.py run --batch linux-gm-search-form --profile windows
python -B run.py run --batch linux-robot-create-cycle --profile windows
python -B run.py run --batch linux-search-create-cycle --profile windows
python -B run.py run --batch linux-party-debug-cycle --profile windows
python -B run.py run --batch linux-web-smoke --profile windows
python -B run.py run --batch linux-web-feedback --profile windows
python -B run.py run --batch full
python -B run.py run --case ENV-NATIVE-001
```

默认工作区为本仓库上两级目录，产物在 `x/dnf-tool/runs/<运行编号>/`。可以使用 `--workspace`、`--output`、`--wsl-distro` 和 `--linux-workspace` 指定环境；默认 WSL 路径按 `/mnt/<盘符>/...` 映射。

支持 `--profile windows` 或 `--profile linux`；Linux 本机可用 `python3 -B run.py run --profile linux`。只运行一个平台时，要求双端的验收项仍显示整体待完成，保留单端的实际结果。Linux 宿主暂不支持反向调度 Windows。

退出码：`0` 所选验收项全部通过，`1` 存在失败，`2` 配置或执行错误，`3` 存在待实现或未完成项。`full` 现阶段预期返回 `3`。

## 扩展方式

`catalog.json` 分开定义验收项、工具与批次：

- `cases`：稳定编号、所属项目、层次、平台、通过条件、检查及 Linux 基准对照字段。盘点现有功能时逐步增加具体项；`planned` 不会自动通过。
- `tools`：可复用观测或操作命令，使用参数数组。标准输出可以提供 JSON 事实，错误和诊断写标准错误。环境相关参数由执行器传入。
- `batches`：选择共用环境的一组验收项。执行器按需选择工具；同一工具每个平台每轮只执行一次，其结果可以支持多项验收。

具体产品功能在 `coverage.json`，由 `case_files` 合并加载并统一校验。运行保存展开后的完整清单与来源哈希，不依赖外部清单才能查看本轮结果。`issues.json` 关联真实问题及复验；`acceptance-profile.json` 固定本轮规模和时限，`docs/archive/progress.md` 记录当前推进位置。

`native-independent-regress` 共用已停止的 Windows 专属实例，依次运行真实元数据 GUI 交互和独立数据副本的离线备份/还原/失败保全/恢复检查；不启动游戏服务，不占用 Linux 固定端口。两个子批次为 `native-gui-regress`、`native-database-regress`。外部 `environment.json` 的 `native_probe_package` 选择已构建整包；适配器核对当前干净 native 源码、构建收据、实际二进制及源数据库未被运行实例占用。父项其他 GUI、服务互斥和协调维护仍需另验。

`native-client-regress` 共用同一停止的实例，只在新文件副本中去除旧客户端关联，真实验 10 类同步/密钥/回滚/重开和主按钮启动独立 GM；原客户端逐文件保持。使用旧回归需要的两份不同 PVF 只读来源，不启动游戏/数据库，不代表同步后资源的业务兼容性。`linux-gm-bubble-regress` 共用当前 GM 产物和测试环境，依次运行三条泡点用例，逐项验证定时奖励、停止及在飞结算配置冻结；所有账目行、两个离线角色、四表/计数器和触发器前后独立核对。既有驱动每条用例各启动一个窗口。它不覆盖全部目标范围、在线刷新或客户端领取。

可用 `native-client-linux-bubble-regress` 按阶段依次运行二者，共用桌面及既有 Windows 文件副本/Linux 服务，无需构造业务联动；GUI 不并行争抢焦点。三个泡点子项各自判定，缺结果或恢复不一致均不能通过。

`linux-gm-connection-encoding-regress` 复用当前 Linux 服务、PVF 和独立 GM，按阶段顺序验九条具体用例：五条连接/排队/锁等待/退出、一条查询串行、三条中文显示与改名存储。可用连接子批次、编码子批次或串行单项分别复验。共用 `gm_guarded_regress.py` 独立比较全部角色/库存/选角槽位、两种账目、四张邮件物品表/计数器/结构/触发器；全部测试账号须离线，既有驱动每条用例启动窗口。驱动最后清理遗留进程，因此正常退出只由显式退出用例证明。

查询串行按被测 GM 进程的实际数据库 TCP 连接归属统计，必须观测到目标查询，不能把同数据库用户的游戏桥接算作 GM，也不能把零采样算通过。WSL localhost 转发会改变源端口，该单项显式使用临时直连；先备份原配置，结束核对所有配置值并恢复原字节，拒绝覆盖其他修改。配置、数据库恢复缺失均不能通过。中文用例同时保存/还原角色主表与选角槽位的原始字节；只检查主表不足以证明恢复。九条用例的分批实测不代表新增合并批次已经整批复跑，也不代表在线客户端或 Windows 服务端全部通过。

`linux-gm-search-form` 验证现有一次性设值语义：数值框的0表示本次不改，当前值看侧栏。中文搜索切换两个离线角色，八个0及金币空值不排设置作业；小幅金币设置只影响选中目标，输入框回0、侧栏和数据库一致，再由真实GUI恢复原值。共用独立全表/结构/计数器恢复检查，不代表全部字段或加载中写入竞态已通过。

`linux-robot-create-cycle` 从手动、全部离线及无创建作业开始，保存当前655张应用表的原行、业务计数器、列定义及配置字节，再实际创建两个假人并核对初始化资源。现有Web没有独立创建按钮，因此创建调用已有Web API；列表刷新、选中上线/下线和解锁后按单UID Purge均操作真实页面。工具等待作业、Web、数据库和actor归属/释放一致，不把作业done当作实际状态已收敛；Purge须匹配具体UID及非零删除收据。最后核对原业务数据/计数器及配置恢复，只允许明确宿主心跳、3011频道时间和保留原行的原ELF周期统计自然变化。当前适配这套小型Linux验收库，快照上限100MiB，直接调用可选1至5个新假人；不覆盖全部职业/宠物、客户端视觉、Cleanup、其他Purge模式或Windows服务端。

`linux-search-create-cycle` 将上述GM单项和robot两项按阶段串行执行，共用Linux服务、桌面和数据基线；各项独立判定。中断后先核实原执行句柄及实际状态，再用 `python -B tools/robot_create_cycle.py --workspace <工作区> --observation-dir <新的恢复目录> --restore-from <原cycle目录>` 调用恢复入口。它核对原运行身份、终态创建归属与原行未变，仅清理能证明为本批新增的残留行并恢复业务计数器；已成功的单UID删除复用唯一原收据，不因观察超时重发。恢复另存收据，保留原失败；恢复成功不将原失败改为通过。

也可直接调用 `python -B tools/native_probe.py gui|database --workspace <工作区> --observation-dir <新的x/dnf-tool目录> --package <整包>`。证据保留既有 native 探针原始收据与真实截图；所有必要检查、实际产物、正常收尾及原数据未变必须一致，部分收据不能通过。数据库恢复窗口使用明确构造的真实磁盘状态，不宣称断电或跨实例恢复已通过。

本机路径放在仓库外 `x/dnf-tool/environment.json`；Windows 构建使用 `native_local` 指向已核验的 LLVM/Zydis 缓存，也可传 `DNF_NATIVE_LOCAL`。原有产品构建入口仍各自负责构建，适配器保留子命令原始输出与收据。Go 检查仅代表源码层次，跳过的集成项单独列出。

Windows 真实会话供多个批次复用：`tools/windows_session.py prepare --workspace <工作区> --source <只读来源实例> --package <本轮构建包>`，随后以相同 `--workspace` 调用 `start`、`status`、`stop`。所有命令前加 `python -B`。准备一次独立数据副本，后续批次复用；停止通过所属控制器正常退出并恢复此前实例选择。`repair-fixture` 仅用于停止状态下修补早期工具准备的副本。

停止会话后，可用 `start --package <新的本轮包>` 切换构建版本，继续使用同一测试数据副本并保存上一轮状态。`tools/client_session.py` 提供独立客户端的 prepare/start/status/stop/align 和必要输入辅助；大资源通过链接共享，启动前检查客户端与服务端 PVF 内容一致。界面输入仍按实际页面观察使用，不把点击本身当作操作生效。

`tools/robot_web_session.py status|online|logout --workspace <工作区> --observation-dir <证据目录>` 在真实浏览器操作并读回实际状态，online 的 `--count` 受当前 profile 约束。`tools/product_checks.py gm-regress ... --case-prefix ui.` 可复用 GM 现有用例；必须显式选择前缀，skip 不算通过。额外 Python 依赖可在外部 environment.json 的 `python_dependency_paths` 配置，不重复安装。

`gm-functional-regress` 将 17 条现有 GM 用例共用一次执行，按 `gm-regressions.json` 的 9 个具体子项分别判断。`parent_cases` 仅关联仍待完整验收的父项；这些 Windows 子项不代表父项或 Linux 服务端效果通过。适配器核对实际选择、完整结果和合计，缺项/截断不能通过；`--collect` 仅表示结果收集完整，具体 pass/fail/skip 由各子项检查，某项失败不会将其他真实通过的子项一起误判。

`linux-gm-data-regress` 共用一轮前置、GM GUI/数据库操作与还原，包含改名、克隆、邮件加载/失败/队列/切角色共 10 条既有用例，按 5 个子项分别判定。当前锁定夹具为离线最高角色44；工具核实所属数据库，预留旧用例需要的空编号并插入一封最小金币邮件，前置收据先保存原计数器、邮件完整字段及源角色数据指纹。结束正常还原；找不到用例等执行失败同样进入还原。恢复拒绝覆盖已变化的源数据、邮件或被其他动作推进的计数器，恢复失败时所有子项不能通过。此批次的 Windows 是 GUI 宿主，实际服务端为 Linux，Windows 服务端对照仍需另验。

夹具也可单独调用 `tools/gm_data_fixture.py prepare|restore --workspace <工作区> --record <新收据或原收据> --server-platform linux`，prepare 另外显式传 `--charac-no 44 --reserve-through 9919`。`run` 另传 `--observation-dir` 和一个或多个 `--case-prefix`，完成准备、真实回归及还原。复用现有 Python 依赖，不更改产品数据库 schema。克隆回归在可选投递表缺失时使用原生 APC 表的非派生主键样本，实际无主键表仍有非空复制断言；可选 test_sooya 不存在时记录不适用，不创建该表。

`linux-gm-ui-regress` 共用17条真实GUI/数据库用例，按8个子项核对布局、Tab顺序、日志、数据库口令控件、单实例、装备等级写入边界、三页非空列表与12轮连接。日志上限用明确标记的文件输入样本验证真实页面只显示最近5000行，样本结束清理，不能当作业务运行日志证据。缺少错误物品样本的模态循环仍单独待验，不因本批通过而宣称全部界面完成。

`linux-gm-management-regress` 共用7条真实GUI/数据用例，按5个子项验证五类物品浏览和关键词筛选、职业/等级写入拒绝及回填、中文文本邮件发送及重拉、封停页清单与查询失败恢复。用例核对测试触发器清理、原字段/计数器不变、测试邮件删除后整表指纹；清单保留每项的准确覆盖范围，不代表附件领取、实际封停/解封或各父项全部通过。

`linux-input-market-regress` 在同一Linux服务端上依次执行GM输入/队列/任务与Robot市场观察，共5个具体子项。GM共8条既有用例：快捷增加、数字/空框/失焦写库、真实前台键盘有符号边界、PVF装备全选入队、TSV导入/导出及任务行操作隔离；保持原数据恢复要求。光标位置和前台必须实际核对，不能把被忽略的按键当作成功拒绝；浏览器观察在GM用例结束后执行。可用两个单独批次只复验相关部分。

`linux-gm-grant-resource-regress` 合并4个GM真实GUI/数据子项和1个robot源码/UDP子项，各自判定。GM验证发放期间切角色仍锁定原目标、特殊物品拒绝直接入包、多件时装/宠物拆邮件与普通物品数量、后续附件失败整批回滚；独立核对两个离线目标的源数据、四张完整表内容和计数器、触发器均恢复。工具只读保存前后快照，恢复由既有产品用例负责；恢复不一致时拒绝通过，不自动覆盖数据。GM在Windows运行，目标服务端为Linux，不代表客户端领取或在线发放。单独复验可选`linux-gm-grant-mail-regress`。

`robot-resource-boundaries` 在Windows/Linux运行15条明确选定的既有测试，覆盖MP不足退普通攻击与恢复施法、免费技能、简单扣费、无效资源、恢复上限/暂停、同步失败重试、可靠重传不重扣、受击门控和换房保留资源。涉及生产状态函数与真实UDP回环，不能替代客户端/真实服务端的资源边界实战；缺项、包终态缺失及任何skip/fail均不能通过。

`linux-scheduler-cycle` 从无会话手动模式开始，通过真实Auto按钮和表单执行20个既有假人的补足、120秒观察、降到10、回补20和停止排空；规模取当前profile，最大20。共用Web、内核actor状态、逐UID数据库登录读回和持久化配置。保留正常自动摆摊：只有明确busy/store/executing的角色可在离线写入/重新登录期间暂时缺少一侧确认，每个UID必须在实际fill策略时限内恢复，全部转换及来源间差异留在samples.jsonl；其他掉线和超时不能通过。它不代表容量、创建、市场交易或重启保持已通过。

该工具先记录恢复点，暂时移除真人账号的Dummylist候选行，保留角色/账号及其他源数据；正常结束停止调度并排空，独立核对磁盘配置字段恢复、真人各角色源数据未变和候选原行恢复。动态自适应参数与磁盘持久化设置分别记录。若工具被中断，先核实原执行句柄终态，再通过既有Web入口正常停止并还原配置，确认无会话后可执行`python -B tools/robot_scheduler_cycle.py --workspace <工作区> --observation-dir <原cycle目录> --restore-candidate`。此入口只验证并恢复原候选行，拒绝覆盖已变化的源数据/候选/配置；恢复通过不会把原失败批次变成通过。私有原行与配置仅存外部证据目录。

`robot_web_session.py market-status --workspace <工作区> --observation-dir <新证据目录> --server-platform linux` 真实点击Market，核对弹窗、仪表盘与API，并通过`linux_market_observe.py`独立读取专属Linux副本的/proc完整程序路径、PID及端口。仅端口监听、同名其他进程或缺少某个服务均不能通过；不保存市场配置、不启停服务或执行交易。此入口目前仅适配Linux目标，不能代表市场全部业务或Windows对照通过。

`linux-market-iteminfo` 在两市场原就绪、自动化关闭、系统库存为空时，实际点击一次 ItemInfo，备份原三份文件并核对业务响应、源与目标哈希/权限、两市场更换 PID 后的真实就绪、game/robot 主 PID 保持。跳过错误目录、业务报错、旧 PID、缺独立读回均拒绝通过；不代表非空库存清理或交易链路。正确同步文件保留供该隔离实例继续使用，原字节留在证据目录，最终维护阶段按恢复记录处理。

`ROBOT-LINUX-ITEM-TRADE-LIVE-001`、`ROBOT-LINUX-GOLD-TRADE-LIVE-001` 记录受控单条交易的完整验收标准与已有 Linux 实测证据。物品已实际成交、领取、重进持久化并核对手续费/押金；临时资产、市场/邮件新增行和计数器已恢复。两项仍为 `planned`，完整 live 重跑工具尚待接入，不能重新分析旧收据就算新一轮通过；邮件文本问号另记 OBS-001，Windows 服务端对照仍待。

独立 Linux Robot 会话的新配置将 ItemInfo 指向私有服务目录，启动时提供同副本的 32 位库与 gconv 路径，避免把隔离实例误当作普通 `/home/neople` 安装。重启市场的进程可位于 chroot 外，归属仍按实际 ELF 完整路径核对，停止与就绪工具不会漏掉它们；环境修正不冒称产品缺陷。部署仍备份完整配置并生成新配置，不迁移旧文件。

GM可单独构建并验收：`product_checks.py gm-regress --gm-build-dir <构建目录>`，或在外部 `environment.json` 设置 `gm_build`。独立目录须含原构建入口生成的 `build-receipt.json`，实际二进制哈希、干净源码提交必须匹配，结果另存实际GM身份；既有整包身份仅表示配套资源来源。这样不必为GM的小修反复重建或改写旧整包。构建仍使用产品已有 `dnf-native/tools/build_gm.py --output <新目录>`，构建产物放工作区外部x目录。

Linux 原服务端静态副本由 `tools/linux_session.py prepare --workspace /mnt/d/cache/dnf` 在现有 WSL 中准备，独立位置 `/root/dnf-tool/game-root`；`init-db` 仅初始化 `/root/dnf-tool/mysql/data` 空数据库，`status` 查看准备记录。它们复用本轮 Windows 静态输入，核对 ELF/PVF 身份，排除旧日志、PID 与 core dump，不覆盖 `/opt/dnfroot` 或旧数据库。这些准备操作没有启动服务，不是 Linux 运行验收。

`tools/database_snapshot.py export` 在 Windows 独立实例运行时锁定导出业务库；正常停服后 `export-access` 临时在 3307 打开同一私有数据库，保存 4 个应用账号的认证哈希与原有权限，随后正常关闭，不导出维护账号。上述命令均需 `--workspace <工作区>`；SQL 和详细错误仅写入外部 private 文件，禁止打印或提交。Linux `start-db` 后依次执行 `restore-linux`、`restore-access-linux`，再 `start-services`。副本内挂载 proc/tmpfs 并直接执行 ELF；`runtime` 核对本轮实际进程、哈希、新日志初始化及连接，`stop-services`/`stop` 正常停止。`start-game` 仅在已确认旧 game 消失后用于已有场景诊断。端口切换前必须确认另一端正常退出，不能把启动动作本身算初始化成功。

Windows 客户端与 GM 可加 `--server-platform linux`，通过独立 Linux 运行身份核对后操作该服务端；GM 仍在 Windows 运行。`client_session.py` 将实际服务端身份写入会话。`product_checks.py` 的顶层 `platform` 为驱动宿主，`runtime.platform` 为实际服务端，二者不同不能混淆。该路径目前可直接调用，尚未将全部 Linux 功能接入主执行器。

`tools/inventory_fixture.py inspect|repair|restore` 处理已实证的专属 Linux 测试库存问题。各命令需 `--workspace` 和仓库外 `--record`；inspect/repair 还需 `--charac-no`，repair 必须逐个指定 `--remove <槽位>:<预期物品ID>`。修改要求所属服务已停止，仅操作独立数据库；拒绝移除当前 PVF 目录中的有效物品，核对原始字段后才替换，并保存精确原始字节供 restore 使用。运行事实记录这些数据库调整，双端对照需应用同一调整或恢复一致基线。此工具不绕过原服务端校验，也不自动清理角色背包。

Linux robot 通过 WSL 调用 `tools/linux_robot_session.py prepare|start|status|stop --workspace /mnt/d/cache/dnf`，固定独立目录 `/root/dnf-tool/robot-runtime`，不操作既有 `/root/robot` 或 `/root/config`。prepare 选用已核验构建及本轮连接输入，生成全新配置，初始手动模式、目标0；运行时由产品生成资源、模板、密钥和状态，并使用有界 stdout sink。维护启停脚本尚未配置，不因此宣称维护功能可用。start/status 核对实际进程、产物哈希、Web/API及所属服务端；失败保留现场，不自动重启。

`robot_web_session.py` 可加 `--server-platform linux`。`manual-config --target 20` 通过真实 Web 保存手动模式并读回配置与内核状态；online/logout 验证异步状态，logout 仅针对本批当前在线记录。`online --synchronous` 只用于通过直接API诊断已结束的失败动作，不能代替真实异步按钮验收。Linux Web 的宿主驱动仍为 Windows：工具先核实所属 Linux robot，再选择 Windows 可达的 localhost/WSL 地址；不修改系统端口转发。`linux-web-smoke` 共用一次浏览器检查；包含的具体子项不代表父级全功能通过。

`windows-ui-smoke` 要求上述会话已启动且 game 已初始化。它使用实际 Edge 浏览器与 GM 窗口，记录所属实例及二进制哈希，不创建整套新环境。此批次目前仅接入 Windows 目标，Linux 目标尚未完成实际会话适配。Web 私有密码使用 `DNF_TOOL_WEB_PASSWORD`，不要写入清单或命令参数。GM 截图为方便保留的真实证据；不强制其他项目截图。

新增自动验收项示例（工具 `inventory` 已存在）：

```json
{
  "id": "ENV-TOOL-001",
  "project": ["dnf-tool"],
  "title": "验收工具仓库可读取",
  "profiles": ["windows", "linux"],
  "mode": "automated",
  "expected": "两端均能读取工具仓库提交",
  "checks": [
    {"tool": "inventory", "kind": "json_equals", "pointer": "/repos/dnf-tool/git_available", "expected": true}
  ]
}
```

检查支持 `json_equals`（JSON pointer）、`stdout_contains` 和 `returncode`。普通事实检查要求命令正常退出；需要验证失败操作时，显式检查预期退出码。`compare` 声明需要按同一 JSON pointer 比较的 Linux、Windows 事实；应选择稳定且有实际含义的字段，避免把路径、时间戳等直接比较。

命令可使用 `{python}`、`{workspace}`、`{tool_root}`、`{platform}`、`{observation_dir}`，最后一项是本轮本工具的独立输出目录。`stage` 数字小的先执行；同阶段只有显式 `parallel_safe: true` 的工具才参与 `--jobs` 并行，其余顺序执行。改变状态的准备、操作和读回放在适当阶段，避免读到过早状态。

同一观测方法需要在操作前后各执行一次时，定义两个调用编号与阶段，复用同一脚本；结果只在同一次调用的验收项之间共享，避免把操作前的快照用于操作后的判定。

初版按轮共享结果，没有跨轮缓存或后台服务生命周期管理。需要长期运行服务时，先把具体场景的准备、就绪检查、观察与恢复做成可复用工具，再决定哪些机制值得统一抽取。不要将后台服务直接作为有退出时间限制的观测命令运行。

每轮保存清单快照、哈希、各工具命令与起止时间、退出码、原始 stdout/stderr、结构化事实和逐项结果。`inventory` 每轮自动记录三个项目及工具仓库的提交、工作区修改标记和 Git 状态明细；这是版本溯源，不代表构建产物、配置或数据已经一致，后续场景需补充实际使用版本和前置状态。

`report.md` 供快速查看，`result.json` 提供判定细节、待办原因和证据索引。一份原始观测可被多个验收项引用。截图按验收需要接入，无统一截图或录像要求。

## 推进原则

`linux-robot-town-controls` 共用公共城镇真人17000015/CID21和两个既有假人，真实Web选中上线、等待actor可执行、Move/Shout、下线，核对Web/原ELF方向坐标停步及数据库。工具`robot_town_cycle.py`也可直接指定`--uid`（1—5个）、`--player-uid`、`--player-cid`，另传workspace和新的observation-dir；当前仅支持已验证共享公共城镇村1区0，拒绝私人房间。原ELF观察器只读指定SHA的/proc内存，最多1000用户节点，检测身份/链表/进程变化，不暂停服务或调用游戏函数。

每轮先保存候选位置、角色village/village_prev和模板原字节；正常结束真实下线、释放actor，精确恢复这些字段并保留自然登录时间。等待原频道人数/职业统计回到开测前状态后，核对全部应用表结构、业务资产和非目标，配置原字节保持。明确的登录元数据和原有安全日志计数可自然前进，不把整库倒回旧时刻。首次工具故障、已完成的旧地点恢复及诊断轮结果分别保留，不能改写为通过。

此自动项只判定机器可核对的控制、状态和恢复，`machine_checks_passed`与`passed`分开：后者保留false，`visual_review_required=true`。完整`linux-robot-town-cycle`另含两个人工实际观察项，当前执行器会保留PENDING；需要真实检查同一轮32帧的姿态/连续位移/朝向/停步和客户端本地/世界四条唯一标记，再在外部acceptance索引记录证据哈希及结论。不能单凭采集完成、作业done或发送成功判定自然度/实际接收。当前Linux代表手动场景已有证据，自动跟随、间隔喊话、战斗跑动及Windows服务端仍另验。

`linux_robot_session.py deploy --workspace /mnt/d/cache/dnf --build-dir <本轮Linux构建目录>` 仅更新已正常停止的独立副本。收据须对应当前干净Robot提交；完整备份旧程序、配置和会话身份（保留最近三份），创建全新分类配置，不自动迁移旧配置。`start`/`stop` 普通重启继续保留当前配置。运行中部署拒绝及真实停止、部署、启动已有实测；备份恢复仍需单独验收。

`robot_web_session.py feedback`（同样传workspace、observation-dir及server-platform）要求手动模式且无在线假人，通过真实按钮完成上线1个成功、离线假人退会失败、同次下线1成功1失败，核对提交提示、页面释放、本轮完整任务计数、最终反馈及实际状态。混合场景临时将独立离线测试账号的login_status设为1，真实下线确认因此失败；这明确是可恢复的残留标记夹具，不是真实在线会话。`robot_login_fixture.py`核实所属数据库、排除真人、先写收据，只修改此字段，结束自动还原且拒绝覆盖其他字段的变化。正常结束无在线假人。中断留下的prepared/applied收据可用`python -B tools/robot_login_fixture.py --workspace <工作区> --record <原login-status-fixture.json> --server-platform linux`显式还原。该场景需要既有Python依赖中的pymysql及GM连接配置，不输出口令。

`linux-web-feedback --profile windows`是上述主执行器批次，已在Linux目标实跑通过；Windows是浏览器宿主，Windows服务端和其他Web业务仍需分别验收。

`robot_web_session.py party-config --party-skills on|off` 通过真实 Party 弹窗保存技能开关并读回兼容状态。默认保留账号范围，也可显式传 `--account-start <包含起点> --account-end <不包含终点>`，拒绝纳入会话中真人账号。`online --uid <已有假人UID>` 可重复指定少量目标，走真实选中行按钮，核对本轮任务计数及实际上线身份；选中行直接提交，未选中时才出现数量弹窗。上述操作不代表组队或技能实战通过。

`client_session.py --window chat` 可单独操作/观察所属客户端的外置聊天窗口，默认选主窗口；`click --button left|right` 记录实际按钮。现有工具已完成真实移动、好友菜单邀请、进图及换房；Enter会打开聊天，进图使用界面指定的Space。工具发出输入仍需按当前界面核实效果，早期输入失效的通用恢复根因未证明，见ENV-007；新版移动复验遇到的加载退出另记ENV-009。

`client_observe.py --workspace <工作区> --server-platform linux|windows --observation-dir <新的x/dnf-tool目录>` 保存所属客户端的连续真实帧和时间/版本收据，默认12帧、间隔0.2秒；`--samples`和`--interval`调整观察窗口。可选`--key 0x25|0x26|0x27|0x28`在短时采样中按住方向键，结束或失败释放；省略即只观察。选图界面可用`--trigger-key 0x20`，先保存首帧再轻按Space并立即采样，不能与持走同时使用；已实测捕获加载、首次接敌和攻击。观察及输入辅助仅在窗口最小化时restore，记录原前台/最小化状态，避免重复发恢复消息；尚未证明旧选图返回现象由此导致。completed只表示采样完成，自然度和业务须另据真实画面判定，不由主执行器自动通过。当前地图可能随机变化，出口按当前画面核实；浏览器和客户端操作依次执行。

`linux-party-debug-cycle` 或 `robot_web_session.py party-debug-cycle --workspace <工作区> --server-platform linux --observation-dir <新证据目录>` 验证Diagnostics真实Start、capturing按钮、Stop & Analyze、完整空报告及ready按钮。要求无在线假人且无活动采集；既有报告先保存。工具拒绝旧采集结果、缺字段、截断报告、掉事件或非USER停止，不自动下线角色。只覆盖空采集生命周期，战斗报告、时间/内存保护及其他Party功能另验。具体实战步骤维护在`coverage.json`的移动、资源和战斗项中，原始结果由`docs/archive/progress.md`引用。

跨宿主组队时，`linux_robot_session.py prepare|deploy --connect-address <可达IPv4>` 指定连接地址，默认选择 Linux 的非回环 IPv4。WSL 重启后，在所属 Robot 停止时用 `network --workspace <WSL工作区>` 刷新地址。该操作可以在 game 初始化前执行，地址变化时先备份主配置并输出前后值。普通 `start` 和 `stop` 保留配置。服务端发布地址由 `linux_client_network.py apply|restore --workspace <WSL工作区> --record <x/dnf-tool内收据>` 管理，`apply` 另需 `--address`。要求所属 game 已停止，调整三处 STUN 和一处 relay。完整私有备份及前后哈希留在外部，恢复前检查配置哈希。运行事实携带调整记录。

Windows 10 的 WSL 2 NAT 对照中，game 默认 `stun_ip=127.0.0.1`，Windows 客户端须能访问本机 STUN 的 UDP 2311、2312、2313。先确认这些端口的进程归属，可在 Native 全栈停止时，使用同一候选包的 `dnf-host-x64.exe` 单独启动 Windows 实例 `services.ini` 中 `[stun]` 指定的原版 ELF。按清单使用 `--root`、loader SHA-256、`--cwd`、`--env`、`--run`、ELF SHA-256 和 `arg0`/`arg1`。启动后在 Windows Python 中调用 Native 的 `tests/probe_core_protocols.py` 里的 `stun()`，确认五个响应、源端口与地址。结束时向该宿主的 `Local\dnf-native-terminate-<PID>` 事件发正常停止请求，向本机 UDP 2311 发送一字节 `0x01` 唤醒接收，再核对宿主退出及三个端口释放。

2026-12-05 实测中，原版 Linux game 的默认回环发布地址下，Windows 缺少 STUN 时，真人 NAT 类型为 0，Robot 为 1，7 月版 `c60803f` 与当前版的组队邀请均失败。直接将三处 STUN 发布地址改成 WSL IPv4 时，实测客户端选角报 `6846`，已恢复。使用同版本原版 STUN 在 Windows 本机提供三个 UDP 端口后，真人 NAT 类型为 2，当前 Robot `cde4684` 已自动接受真人邀请、共同进入洛兰首房，观察到 Robot 受击及 HP 恢复。组队兼容补丁在两轮中都已启用，账号范围覆盖目标。此现象应先检查网络准备和实际游戏设置。

先在真实场景中形成具体清单和工具，按批次逐步验收。已有单次脚本先审阅、提炼并参数化，再按需接入；不批量搬入历史产物。

每批尽量同时或依次覆盖多个项目、多层或多个功能，复用环境。发现影响交付的真实缺陷后修复并回归相关批次；额外功能与无必要改造不自动纳入。Web 本身、Web 各功能与内核均须覆盖。native 兼容性以 Linux 表现为基准。

每项逐步明确前置条件、运行规模、观察时长、结果和必要恢复操作。人工观察先保留为待完成项，待接入真实观察记录方式后再判定，不以静态数据代替移动自然度等实际体验。

## 自检

`linux-gm-bridge-export --profile windows`复用Linux目标及当前GM产物，通过真实说明窗和目录选择器导出三文件；私有配置只存本轮外部export目录。`gm_bridge_fixture.py apply|probe|restore --workspace <WSL工作区> --record <外部收据>`仅操作独立Linux副本；apply另传成功导出的`--export-directory`，须先正常停止game且无在线账号。probe核对23表和11版本新鲜心跳；restore拒绝外部文件/schema变化或未决队列，恢复原文件并读回清理。当前`fixtures/gm-bridge/linux-install.json`为active，apply/probe已实跑，restore仍待维护批次，不能把安装成功当恢复完成。`linux_session.py stop-game`只正常停止记录中的game并核对其他服务保持，超时保留现场。

`linux-gm-online-coin-cycle --profile windows`须有已部署桥接、真实CID21在线及同账号CID16，两角色复活币均为可恢复正余额。真实GUI先验非当前角色拒绝，再对当前角色原值→+2→原值，核对原游戏saved回执、页面反馈、双角色资产恢复与无未决队列，并正常关闭GM。工具保存同客户端三帧，自动结果不代替画面结论；逐帧核对后在该批次目录保存绑定facts/图片哈希的`visual-review.json`。现有批次已实测且最终三帧显示5→7→5，不代表其他在线能力、重登持久化或Windows目标通过。

```powershell
python -B -m unittest discover -s tests
python -B run.py validate
```

测试临时文件写到 `x/dnf-tool/tests`，运行记录不写入源码仓库。当前仅创建本地 Git 仓库，未配置远端。
