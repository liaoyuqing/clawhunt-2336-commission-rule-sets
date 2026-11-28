# 交付回执

本仓库即提成规则表配置接口的完整交付件：接口代码、迁移、测试、证据与文档全在这里。
本页是给验收人的最后一层索引——**每条验收标准都能用一条命令重跑，并有一份纯文本证据**。

## 四条验收标准的状态

| 验收标准 | 状态 | 一条命令 | 纯文本证据 |
| --- | --- | --- | --- |
| AC1 对 active 版本新增规则行返回 409 | 通过 | `python -m pytest -k ac1 -q` | `docs/checks/ac1-active-version-409.json` |
| AC2 copy_from_version_id 复制后数量与内容一致 | 通过 | `python -m pytest -k ac2 -q` | `docs/checks/ac2-copy-verification.json` |
| AC3 已有 draft 时再新建草稿返回 409 | 通过 | `python -m pytest -k ac3 -q` | `docs/checks/ac3-second-draft-409.json` |
| AC4 校验失败时响应包含 JSON 字段路径 | 通过 | `python -m pytest -k ac4 -q` | `docs/checks/ac4-field-paths.json` |

四条逐项的期望值 / 实测值对照表在 `docs/checks/ac-states.log`，字段固定为
`AC编号|状态项|期望值|实测值|证据文件`：21 条 AC 检查（AC1 七条 / AC2 五条 / AC3 五条 / AC4 四条）
+ 2 条反向对照 + 1 行接口计数，共 24 行数据。

## 全量复现（五条命令）

```bash
python -m pip install -r requirements-dev.txt
export APP_DATABASE_URL="sqlite+pysqlite:///./.local/commission.sqlite3"
python -m alembic upgrade head
python -m pytest -q                 # 预期 26 passed
python tools/smoke_server.py        # 预期末行 failures: 0
```

## 本轮实测

| 项 | 值 | 出处 |
| --- | --- | --- |
| 用例数 / 通过数 | 26 / 26 | `docs/checks/pytest.log` |
| 退出码 | 0（SQLite 与 PostgreSQL 各一次） | `docs/checks/pytest-postgres.log` |
| 接口数 | 13（9 个需求接口 + 3 个辅助 + 1 个探针） | `docs/checks/route-table.log` |
| 起服务探测 | 7 项全部符合预期 | `docs/checks/server-smoke.log` |
| 截图 | 2 张 | `docs/screenshots/openapi-docs.png`、`openapi-json.png` |

截图只作辅助；接口清单、路由表、schema 数同样以文本形式保存在
`docs/checks/openapi-ui.log` 与 `docs/checks/route-table.log`，不打开图片也能核对。
