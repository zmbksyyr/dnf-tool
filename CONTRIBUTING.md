# 贡献指南

## 分支

- `main` 只接受评审通过的合并，**不直接提交**。
- 治理与重构在 `governance/cleanup` 上进行，按批次提交，一批一个原子提交。

## 提交信息

Conventional Commits：`type(scope): subject`

- type：`feat` / `fix` / `refactor` / `style` / `perf` / `test` / `docs` / `build` / `ci` / `chore`
- scope：受影响的包或文件域
- body 写三件事：**为什么改、影响范围、怎么验证**
- 无自动化覆盖的改动必须写：`无自动化覆盖，验证方式=...`

## 通用规则

- 不新增第三方依赖；标准库或已有依赖能解决的，不引入新包。
- 删除代码前先确认无引用（grep 全库 + 构建 + 测试）。
- 结构调整只搬代码、不改行为；每批改动后跑对应验证。
- 文档合并时在文首标注「合并自 xxx」，原文进 `docs/archive/`。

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
