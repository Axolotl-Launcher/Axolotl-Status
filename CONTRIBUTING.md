# 贡献规范

## 提交信息

使用 Conventional Commits：

```
<type>(<scope>): <subject>
```

- `type`：`feat` / `fix` / `refactor` / `perf` / `test` / `docs` / `build` / `ci` / `chore`
- `scope`：模块名，如 `probes`、`api`、`engine`、`accounts`
- `subject`：英文或中文均可，不超过 72 字符，祈使语气

示例：

```
feat(probes): add confirmation and recovery state machine
fix(api): return 409 when an episode is already open
chore(repo): add editorconfig and pre-commit hooks
```

## 分支

- `main` 保持可运行、测试通过。
- 功能分支：`feat/<short-name>`；修复分支：`fix/<short-name>`。
- 合并前必须通过 `make lint` 与 `make test`。

## 代码约定

- **代码注释与 docstring 一律使用英文**；面向用户的文案与文档使用中文。
- 遵循 `ruff` 配置（行宽 100，启用 `S` 安全规则与 `DJ` Django 规则）。
- 不提交注释掉的代码、未使用的依赖或空壳实现。
- 数据库结构变更必须提供迁移，且迁移只允许向前（forward-only）。
- 状态机、分区、清理等关键逻辑必须有单元测试。

## 安全

- 禁止把密钥、令牌、密码写入代码、日志或提交历史。
- 所有外部输入在边界处校验（DRF serializer / JSON Schema），内部调用不做重复校验。
- 涉及鉴权、加密、探测脚本执行的改动必须显式说明威胁模型与缓解措施。
- 发现安全问题请不要公开提交 issue，直接联系维护者。

## 目录与文件

- 后端代码放在 `backend/`，不要在其他位置新增 Python 包。
- 设计稿、调研笔记等草稿放入 `.agents/plans/`，该目录已被 git 忽略。
- 临时脚本不要提交；确需保留的工具放入 `backend/tools/` 并附说明。
