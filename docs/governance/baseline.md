# 治理基线（W0）

- 日期：2026-12-07
- 分支：`governance/cleanup`
- 环境：Windows 10 x64 19044 · Python 3.14.6 · Go 1.26.4 · zig 0.17.0
- 记录人：治理执行（提交身份沿用仓库既有 `Codex <codex@openai.com>`）

## 检查结果

| 检查 | 命令 | 结果 | 备注 |
|---|---|---|---|
| 清单校验 | `python -B run.py validate` | **通过**（exit 0） | 187 项 / 44 工具 / 71 批次 |
| 单元测试 | `python -B -m unittest discover -s tests` | **通过** | 129 个用例，1 个跳过 |

## 结论

清单与测试均通过。注意测试对运行目录与临时目录可写性敏感；
在受限环境（只读沙箱）中会有大量 `PermissionError`，那不是代码缺陷。
