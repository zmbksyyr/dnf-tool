# 变更记录

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循语义化版本。
历史逐条验证记录暂时保留在 git log 与各仓库原有文档中，W2 阶段统一归档到 `docs/archive/`。

## [Unreleased]

### Added

- 治理基线：新增 `CONTRIBUTING.md`、`.editorconfig`，建立 `governance/cleanup` 分支与提交约定。

### Added

- `tools/governance_metrics.py`：只读汇总四仓库文档体量、源码规模、TODO、哈希字面量与提交规范覆盖率。

### Changed

- 文档重组：`PLAYBOOK.md` 与旧 README 正文合并为 `docs/runbook.md`；`progress.md` 原文归档到
  `docs/archive/`；README 改为权威入口（合并自 `PLAYBOOK.md`、`README.md`、`progress.md`）。
