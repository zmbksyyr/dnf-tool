# 变更记录

## [Unreleased]

### Added

- 治理基线：新增 `CONTRIBUTING.md`、`.editorconfig`，建立 `governance/cleanup` 分支与提交约定。
- `tools/governance_metrics.py`：四仓库治理度量（文档体量、源码规模、TODO、哈希字面量、提交规范覆盖率）。
- CI workflow：清单校验 + 单元测试。
- `tools/owned_assets.py` 与 6 个单测；`tests/test_runner_validation.py`、`tests/test_dummylist_columns.py`。

<!-- governance-wave -->

### Changed

- 归属配置仅在文件缺失时使用默认值；损坏 JSON、错误类型或范围会在写操作前失败。
- Robot 城镇恢复恢复前按实际列核对全部非坐标数据。
- Linux 数据库目录检查统一使用 `owned_assets` 配置，支持非默认隔离目录。
- 文档重组：`PLAYBOOK.md` 与旧 README 正文合并为 `docs/runbook.md`，`progress.md` 归档到 `docs/archive/`，README 改为权威入口。
- Dummylist 读写改为显式列名（不再依赖 `SELECT *` 的物理列序）；快照表名查找大小写不敏感。
- `runner.py` 拆分 `load_cases` / `validate_catalog`，一次报告全部清单问题。
- 自有 UID 段与隔离数据库路径收敛到 `acceptance-profile.json` + `tools/owned_assets.py`。
- README/AGENTS 明确 `pymysql`、`Pillow` 是惰性可选依赖。
