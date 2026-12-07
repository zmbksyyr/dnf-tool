# dnf-tool

当前已按用户要求收尾交接；入口为 [HANDOFF.md](HANDOFF.md) 和 `progress.md` 顶部 v35。服务已停止，三个项目全面验收仍未完成；以下批次用法供以后安排继续时复用。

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

具体产品功能在 `coverage.json`，由 `case_files` 合并加载并统一校验。运行保存展开后的完整清单与来源哈希，不依赖外部清单才能查看本轮结果。`issues.json` 关联真实问题及复验；`acceptance-profile.json` 固定本轮规模和时限，`progress.md` 记录当前推进位置。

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

`linux-party-debug-cycle` 或 `robot_web_session.py party-debug-cycle --workspace <工作区> --server-platform linux --observation-dir <新证据目录>` 验证Diagnostics真实Start、capturing按钮、Stop & Analyze、完整空报告及ready按钮。要求无在线假人且无活动采集；既有报告先保存。工具拒绝旧采集结果、缺字段、截断报告、掉事件或非USER停止，不自动下线角色。只覆盖空采集生命周期，战斗报告、时间/内存保护及其他Party功能另验。具体实战步骤维护在`coverage.json`的移动、资源和战斗项中，原始结果由`progress.md`引用。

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
