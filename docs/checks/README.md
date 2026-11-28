# 证据目录

本目录全部是**文本或 JSON**，平台只读正文与文本文件，因此每条验收标准都在这里有可核对的落点。

| 文件 | 内容 | 对应 |
| --- | --- | --- |
| `ac-states.log` | 机器可读检查表，字段固定为 `AC编号\|状态项\|期望值\|实测值\|证据文件`；21 条 AC 检查 + 2 条反向对照 | AC1–AC4 |
| `ac1-active-version-409.json` | 向 active 版本写规则行的请求与响应原文（409 / `VERSION_NOT_EDITABLE`） | AC1 |
| `ac2-copy-verification.json` | 源版本 3 行与副本 3 行的逐行内容、`rows_identical` | AC2 |
| `ac3-second-draft-409.json` | 已有 draft 时新建草稿的响应（409 / `VERSION_OPEN_EXISTS`），以及与 AC1 的 code 对比 | AC3 |
| `ac4-field-paths.json` | 非法规则体原文与响应里的 `field_paths` | AC4 |
| `negative-control.json` | 同路由提交合法体返回 201、非法体返回 422，证明断言非空壳 | 反向对照 |
| `pytest.log` | `python -m pytest -q` 的原始输出（SQLite） | 全部 |
| `pytest-postgres.log` | 同一套用例在 PostgreSQL 上的原始输出 | 全部 |
| `pytest-junit.xml` | JUnit XML，26 个 testcase | 全部 |
| `alembic-migrate.log` | `upgrade head` → `downgrade base` → `upgrade head` 的原始输出 | 迁移 |
| `alembic-postgres.log` | 在 PostgreSQL 上执行迁移的原始输出 | 迁移 |
| `seed.log` | 演示数据装载输出 | 运行 |
| `pip-install.log` | 依赖安装输出 | 运行 |
| `openapi.json` | 生成的 OpenAPI 文档全文 | 接口契约 |
| `route-table.log` | 每个路由的方法、路径与响应码 | 接口契约 |
| `openapi-ui.log` | 文档页截图记录（文件名、字节数、13 个 operation、16 个 schema） | OpenAPI 截图 |
| `evidence-run.log` | `tools/make_evidence.py` 的完整控制台输出 | 复现 |
| `openapi-capture.log` | `tools/capture_openapi.py` 的完整控制台输出 | 复现 |

重新生成全部证据：

```bash
python -m pytest -q --junitxml=docs/checks/pytest-junit.xml > docs/checks/pytest.log 2>&1
python tools/make_evidence.py > docs/checks/evidence-run.log 2>&1
python tools/capture_openapi.py > docs/checks/openapi-capture.log 2>&1
```

截图在 `docs/screenshots/`：`openapi-docs.png` 是 `/docs` 页面（13 个接口全部展开），
`openapi-json.png` 是 `/openapi.json` 的原始文档。两页的接口数量、标题、版本号同时记在
`openapi-ui.log` 里，**不打开图片也能核对**。
