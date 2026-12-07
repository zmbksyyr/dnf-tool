# dnf-tool

`dnf-tool` 编排 GM、Native 和 Robot 的验收。`run.py` 按批次调用工具，将原始输出、事实与判定写入 `x/dnf-tool/runs/<运行编号>/`。完整版本复跑仍待完成。[实测手册](docs/runbook.md)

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
| `docs/runbook.md` | B0–B12 实测手册 |
| `docs/archive/` | 历史进度与原文索引 |

## 添加验收项

在 `catalog.json` 中登记稳定用例编号、平台、检查及工具参数，将共用环境的用例编入批次。运行 `run.py validate` 后按批次验证。判定依据为真实入口和有效收据，`planned`、跳过、超时及无效输出均不能计入 PASS。[清单示例](docs/runbook.md#10-运行与扩展)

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
| [交接记录](HANDOFF.md) | 2026-12-03 停止现场与验收缺口 |
| [实测手册](docs/runbook.md) | 批次、功能清单、恢复步骤与工具扩展示例 |
| [进度索引](docs/archive/progress.md) | v1–v35 历史结果及原始收据位置 |
| [REVIEW-3.0.3.md](REVIEW-3.0.3.md) | 3.0.3 缺陷评审记录 |
| [CONTRIBUTING.md](CONTRIBUTING.md) | 分支、提交与验证约定 |
| [CHANGELOG.md](CHANGELOG.md) | 变更记录 |
