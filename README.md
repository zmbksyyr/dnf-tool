# dnf-tool

三个 DNF 项目（`dnf-gm`、`dnf-native`、`dnf-robot`）的**验收编排器**：用声明式清单描述验收项，
在真实环境里驱动工具、采集证据、按三态判定，并把每轮结果落盘。

- 清单：`catalog.json`（cases / tools / batches）+ `coverage.json`（产品功能覆盖）
- 运行：`run.py` → 按批次调用 `tools/*.py`，结果写 `x/dnf-tool/runs/<运行编号>/`
- 判定：`PASS` / `FAIL` / `PENDING`；`planned`、超时、无效输出一律不得 PASS

## 当前状态

已按用户要求收尾交接，入口是 [HANDOFF.md](HANDOFF.md) 与 [docs/archive/progress.md](docs/archive/progress.md)。
三个产品的全面验收与固定版本完整复跑仍未完成；批次用法见 [docs/runbook.md](docs/runbook.md)。

## 环境要求

- Python 3.10+，默认只用标准库。
- `pymysql`（数据库核对）与 `Pillow`（截图观察）是**可选**依赖，只有用到对应工具时才需要。
- 本机路径放在仓库外 `x/dnf-tool/environment.json`，不提交。

## 快速开始

```powershell
python -B run.py list                       # 列出批次
python -B run.py validate                   # 校验清单
python -B run.py run --batch environment --jobs 2
python -B run.py run --batch discovery --profile windows
python -B run.py run --case ENV-NATIVE-001
python -B run.py run --batch full           # 现阶段预期返回 3
```

`--profile windows|linux` 选择执行宿主；Linux 本机可用 `python3 -B run.py run --profile linux`。
默认工作区是仓库上两级目录，可用 `--workspace`、`--output`、`--wsl-distro`、`--linux-workspace` 指定。

## 退出码

| 码 | 含义 |
|---|---|
| 0 | 所选验收项全部通过 |
| 1 | 存在失败 |
| 2 | 配置或执行错误 |
| 3 | 存在未实现或未完成项 |

## 目录

| 路径 | 内容 |
|---|---|
| `dnf_tool/runner.py` | 执行器：清单合并、分阶段执行、逐项判定、证据落盘 |
| `run.py` | 入口 |
| `catalog.json` | 验收项、工具与批次 |
| `coverage.json` | 产品功能覆盖，按 `case_files` 合并加载 |
| `issues.json` | 真实问题与复验记录 |
| `acceptance-profile.json` | 本轮规模与时限 |
| `tools/` | 观测/操作命令，标准输出给事实，诊断走标准错误 |
| `tests/` | 工具自身单元测试 |
| `docs/runbook.md` | 批次执行手册（含逐工具说明） |
| `docs/archive/` | 历史进度与评审原文 |

## 扩展方式

1. 在 `catalog.json` 的 `cases` 增加验收项（稳定编号、平台、通过条件、checks）。
2. 需要执行命令时，在 `tools` 增加条目；参数用数组，可引用 `{python}`、`{workspace}`、
   `{tool_root}`、`{platform}`、`{observation_dir}`。
3. 在 `batches` 中把共享环境的项组合起来；同一工具每平台每轮只执行一次。
4. `python -B run.py validate` 通过后再跑；新增结构参考 `docs/runbook.md` 的示例。

## 边界

- 环境检查、源码测试与构建通过，**不代表产品功能验收通过**。
- `planned` 项不会自动通过；`skip` 不计入通过。
- 证据（原始 stdout/stderr、事实、收据）必须先于变更落盘；判定内核不允许把不确定结果写成 PASS。

## 治理度量

```powershell
python -B tools/governance_metrics.py              # 四仓库汇总表
python -B tools/governance_metrics.py --format json
```

只读扫描同级仓库，输出文档体量、源码规模、测试文件数、最大文件、TODO、哈希字面量、
提交规范覆盖率；用于比较治理前后的趋势，不是代码质量评分。

## 文档

| 文档 | 用途 |
|---|---|
| [HANDOFF.md](HANDOFF.md) | 当前交接状态与续做入口 |
| [docs/runbook.md](docs/runbook.md) | 全量验收手册（合并自 `PLAYBOOK.md` 与旧 README 正文） |
| [docs/archive/progress.md](docs/archive/progress.md) | 历史执行进度（v1–v35，原文归档） |
| [REVIEW-3.0.3.md](REVIEW-3.0.3.md) | 3.0.3 缺陷评审记录 |
| [CONTRIBUTING.md](CONTRIBUTING.md) | 分支、提交与验证约定 |
| [CHANGELOG.md](CHANGELOG.md) | 变更记录 |
