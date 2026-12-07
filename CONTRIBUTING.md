# 贡献指南

治理与重构在 `governance/cleanup` 分批提交，评审通过后合并到 `main`。每个提交只处理一个改动。

提交标题用 `type(scope): subject`。type 可选 `feat`、`fix`、`refactor`、`style`、`perf`、`test`、`docs`、`build`、`ci`、`chore`。正文写明原因、范围和验证结果；无自动化覆盖时写 `无自动化覆盖，验证方式=...`。

复用标准库和已有依赖。删除代码前检查全库引用、构建和测试。结构调整保持原行为。合并文档时在文首标注来源，原文存入 `docs/archive/`。

## 提交前检查

```powershell
python -B run.py validate
python -B -m unittest discover -s tests
```

测试依赖可写的临时目录，CI 与本地都要固定工作目录。

## 不动的区域

- `dnf_tool/runner.py` 的判定内核：三态、类型严格相等、超时与非零退出不得 PASS
- 收据先于变更的落盘顺序，以及 `restore_guard`/`additions` 的「不一致即 raise」
- `facts["scope"]` 的否定性声明（"不证明什么"不得删）
- planned 项永为 PENDING；fresh 目录拒绝复用；子进程只用 argv、不用 shell

## 依赖

仓库只应依赖 **Python 标准库**。`pymysql`、`Pillow` 是可选惰性依赖，不得变成必需。
