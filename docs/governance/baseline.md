# 治理基线（W0）

2026-12-07 · `governance/cleanup` · Windows 10 x64 19044 · Python 3.14.6 · Go 1.26.4 · zig 0.17.0

## 检查结果

| 检查 | 命令 | 结果 | 备注 |
|---|---|---|---|
| 清单校验 | `python -B run.py validate` | **通过**（exit 0） | 187 项 / 44 工具 / 71 批次 |
| 单元测试 | `python -B -m unittest discover -s tests` | **通过** | 129 个用例，1 个跳过 |

测试需要可写的工作目录和临时目录。
