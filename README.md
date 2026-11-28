# 提成规则表配置接口（版本草稿与规则行增删改）

会员空间平台 · 提成规则表模块的后端实现。接口前缀 `/api/admin/commission`。

- 技术栈：Python 3.11+ / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16（本地可用 SQLite）/ Pydantic 2
- 金额一律整数「分」（`*_cents`），比例一律整数基点（`rate_bp`，1 bp = 0.01%）
- 业务表统一带 `id(UUID)`、`org_id`、`site_id`、`created_at`、`created_by`、`updated_at`、`deleted_at`（软删除）
- 配置与凭证只从环境变量读取（`.env.example` 只列变量名，不含任何真实值）
- 依赖 S2-IAM（身份 / 角色 / 数据范围）另单交付，本仓库以**接口桩**实现，对接点见下文「S2-IAM 对接点」

---

## 1. 依赖与运行环境

### 1.1 需要什么

| 依赖 | 版本 | 用途 | 是否必需 |
| --- | --- | --- | --- |
| Python | 3.11+ | 运行时 | 必需 |
| fastapi | 0.115.x | HTTP 层 | 必需 |
| uvicorn | 0.34.x | 本地起服务 | 跑接口必需，跑测试不需要 |
| SQLAlchemy | 2.0.x | ORM | 必需 |
| alembic | 1.14.x | 迁移 | 建表必需 |
| pydantic | 2.10.x | 请求/响应模型 | 必需 |
| jsonschema | 4.23.x | 规则行 JSON Schema 校验 | 必需 |
| psycopg | 3.2.x | PostgreSQL 驱动（部署用） | 用 PG 时必需 |
| pytest / httpx | 8.3 / 0.28 | 接口测试 | 跑测试必需 |
| PostgreSQL | 16 | 部署数据库 | 不装也能跑：默认用 SQLite |
| Redis | — | **本单不需要** | 不需要 |
| S2-IAM 服务 | — | 身份校验 | **不需要**：内置桩，见第 5 节 |

前端、消息队列、对象存储本单都不涉及。

### 1.2 从零跑起来（四条命令）

```bash
python -m pip install -r requirements-dev.txt          # 1. 装依赖
cp .env.example .env                                   # 2. 按需改 APP_DATABASE_URL
export APP_DATABASE_URL="sqlite+pysqlite:///./.local/commission.sqlite3"
python -m alembic upgrade head                         # 3. 建表（迁移脚本在建）
python -m app.cli.seed                                 # 4. 灌一份虚构演示数据
python -m uvicorn app.main:app --port 8000             # 5. 起服务
```

预期输出（逐条）：

```text
$ python -m alembic upgrade head
INFO  [alembic.runtime.migration] Context impl SQLiteImpl.
INFO  [alembic.runtime.migration] Will assume non-transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 0001_commission, commission rule sets, versions and rule rows
# 退出码 0，数据库里出现 3 张业务表 + alembic_version

$ python -m app.cli.seed
{'rule_set_id': '<uuid>', 'version_id': '<uuid>', 'created': True}

$ python -m uvicorn app.main:app --port 8000
INFO:     Uvicorn running on  (Press CTRL+C to quit)
INFO:     Application startup complete.
```

起服务后打开文档页 `/docs`（Swagger UI，静态资源随仓库自带，无需外网），
共 **13 个接口**，其中 9 个属本单需求的接口表、3 个是状态推进用的辅助接口（见第 6 节）、1 个是存活探针。

用 PostgreSQL 16 时只改一个变量即可，迁移脚本对其余部分一致：

```bash
export APP_DATABASE_URL="postgresql+psycopg://<user>:<password>@<host>:5432/<database>"
python -m alembic upgrade head
```

---

## 2. 测试：怎么跑、跑出什么

```bash
python -m pytest                                     # 默认 SQLite 内存库，无需外部依赖
python -m pytest --junitxml=docs/checks/pytest-junit.xml
TEST_DATABASE_URL="postgresql+psycopg://<user>:<password>@<host>:5432/<database>" python -m pytest
```

预期输出：

```text
$ python -m pytest -q
..........................                                               [100%]
26 passed, 1 warning in 3.41s
```

- 用例数 **26**，全部在 `tests/test_rule_sets_api.py`，共 1 个测试文件 + 1 个 `tests/conftest.py`
- 四条验收标准各至少一条独立用例，函数名以 `test_ac1_` / `test_ac2_` / `test_ac3_` / `test_ac4_` 开头，便于按 AC 过滤：`python -m pytest -k ac1`
- 原始输出与 junit 留在 `docs/checks/pytest.log` 与 `docs/checks/pytest-junit.xml`（上面的 3.41s 就是该文件记录的那次运行）
- 服务能起、路由能答也留了文本证据：`python tools/smoke_server.py` 起一个临时端口的 uvicorn，
  逐个探测 `/healthz`、`/openapi.json`、`/docs`、自带静态资源与带/不带凭据的列表接口，
  写入 `docs/checks/server-smoke.log`（末行 `failures: 0`，退出码 0）
- `python tools/check_refs.py` 校验文档里提到的每个文件都真实存在（末行 `missing: none`，退出码 0）
- 同一套用例在 PostgreSQL 上也跑过一遍（`docs/checks/pytest-postgres.log`，26 passed）：本机测试服务器是
  PostgreSQL 15.19，而需求约定部署版本为 16；迁移脚本与 ORM 只用到 15/16 都稳定支持的特性
  （`sa.Uuid`、唯一约束、`json` 列），未使用任何 16 专有语法

---

## 3. 接口一览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/admin/commission/rule-sets` | 规则表列表，含当前生效版本号、生效日期、待审批版本数 |
| POST | `/api/admin/commission/rule-sets` | 新建规则表（`scope=group` 集团通用 / `scope=site` 指定会所） |
| GET | `/api/admin/commission/rule-sets/{id}/versions` | 版本列表 |
| POST | `/api/admin/commission/rule-sets/{id}/versions` | 新建草稿，可选 `copy_from_version_id` 复制全部规则行 |
| GET | `/api/admin/commission/versions/{vid}` | 版本详情 + 全部规则行 |
| POST | `/api/admin/commission/versions/{vid}/items` | 新增规则行（只允许 draft） |
| PATCH | `/api/admin/commission/items/{iid}` | 修改规则行（只允许 draft） |
| DELETE | `/api/admin/commission/items/{iid}` | 软删除规则行（只允许 draft） |
| POST | `/api/admin/commission/versions/{vid}/items/reorder` | 批量调整 priority |
| POST | `/api/admin/commission/versions/{vid}/submit` | **辅助**：draft → pending_approval |
| POST | `/api/admin/commission/versions/{vid}/approve` | **辅助**：pending_approval → active（旧的 active 转 archived） |
| DELETE | `/api/admin/commission/versions/{vid}` | **辅助**：丢弃草稿并释放占用位 |
| GET | `/healthz` | 存活探针 |

辅助接口在原需求接口表之外，原因见第 6 节。

### 3.1 统一错误信封

所有失败都是同一个形状，字段路径永远在顶层 `field_paths`：

```json
{
  "error": {
    "code": "RULE_ITEM_VALIDATION_FAILED",
    "message": "rule row failed JSON Schema validation",
    "details": [
      {"path": "$.rule.tiers[1].rate_bp", "message": "12000 is greater than the maximum of 10000", "kind": "json_schema"}
    ]
  },
  "field_paths": ["$.rule.tiers[1].rate_bp"]
}
```

### 3.2 两个 409 的区别（重要）

两条验收标准都要求 409，但成因不同，机器码也不同，客户端据此决定下一步动作：

| 触发条件 | 状态 | `error.code` | `error.context` | 调用方该做什么 |
| --- | --- | --- | --- | --- |
| 向**非 draft** 版本写规则行（active / pending_approval / archived） | 409 | `VERSION_NOT_EDITABLE` | `{version_no, status, allowed_statuses:["draft"]}` | 停手，这个版本已发布或待审批，要改先开新草稿 |
| 规则表**已占用位**时再新建草稿（存在 draft 或 pending_approval） | 409 | `VERSION_OPEN_EXISTS` | `{open_version_id, open_version_no, open_version_status}` | 打开已有的那个草稿继续改，不要新建 |

前者是「这个版本不能改」，后者是「这张表不能同时有两个在编版本」；
若只返回 409 不带机器码，前端只能弹一句万能提示，所以两者必须能区分。

---

## 4. 逐条验收标准 → 实现 → 证据

每条都能用一条命令复跑（`python -m pytest -k acN`），
并在 `docs/checks/ac-states.log` 里有一行机器可读记录，
字段固定为 `AC编号|状态项|期望值|实测值|证据文件`。

### AC1 对 active 版本新增规则行返回 409

- 实现：`app/services/rules.py` 的 `_assert_draft()`，被 `add_item` / `patch_item` / `delete_item` / `reorder_items` 四个写入口调用
- 用例：`tests/test_rule_sets_api.py::test_ac1_rule_rows_cannot_be_added_to_an_active_version`、
  `::test_ac1_active_version_also_refuses_patch_delete_and_reorder`
- 证据：`docs/checks/ac1-active-version-409.json`（含请求、响应状态、`error.code`、`error.context`）、
  `docs/checks/ac-states.log` 中 `AC1` 开头的 7 行
- 复跑：`python -m pytest -k ac1 -q` → 预期 `2 passed`

### AC2 copy_from_version_id 复制后规则行数量与内容一致

- 实现：`app/services/rules.py` 的 `create_version()`，在同一事务内按 priority 顺序复制
  `priority / rule_code / payload / payload_hash`，响应回填 `copied_item_count`
- 用例：`::test_ac2_copy_reproduces_row_count_and_content`（3 行，逐行比对 priority + rule_code + 规则体，
  并验证复制后改副本不影响源版本）、`::test_ac2_copy_of_another_rule_set_is_refused`
- 证据：`docs/checks/ac2-copy-verification.json`（源 3 行 / 副本 3 行 / `rows_identical: true`，两侧逐行内容都在文件里）
- 复跑：`python -m pytest -k ac2 -q` → 预期 `2 passed`

### AC3 已有 draft 时再新建草稿返回 409

- 实现：`create_version()` 先查 `open_slot` 占用，再靠唯一约束 `uq_version_rule_set_open_slot` 兜住并发（`IntegrityError` → 同样 409）
- 用例：`::test_ac3_second_draft_is_refused_with_409`、`::test_ac3_pending_approval_also_holds_the_slot`、
  `::test_ac3_slot_is_released_after_activation_and_after_discard`、`::test_ac1_and_ac3_are_different_conflicts`
- 证据：`docs/checks/ac3-second-draft-409.json`（普通新建与带 copy 的新建都 409，且与 AC1 的 code 不同）
- 复跑：`python -m pytest -k ac3 -q` → 预期 `3 passed`（`test_ac1_and_ac3_are_different_conflicts` 同时属 AC1/AC3）

### AC4 规则行校验失败时响应包含 JSON 字段路径

- 实现：`app/services/validator.py`（jsonschema Draft 2020-12）+
  Schema 文件 `app/schemas/commission-rule-item.schema.json`；`required` 与 `additionalProperties`
  这两类「报在父对象上」的错误被展开到具体成员路径，数组下标保留
- 用例：`::test_ac4_validation_failure_returns_json_field_paths`、
  `::test_ac4_nested_and_type_errors_are_reported_with_indexes`、`::test_ac4_patch_is_validated_as_well`、
  `::test_ac4_request_schema_error_also_returns_paths`
- 证据：`docs/checks/ac4-field-paths.json`（原样记录提交的非法规则体与响应字段路径）
- 复跑：`python -m pytest -k ac4 -q` → 预期 `4 passed`

### 反向对照

`docs/checks/negative-control.json`：同一条路由在 draft 上提交**合法**规则返回 201，
提交非法规则返回 422 —— 证明 AC4 的断言不是恒真空壳。`ac-states.log` 里对应 `CTRL` 两行。

---

## 5. S2-IAM 对接点

真实身份服务由另一工单交付，本仓库只在一个文件里碰它：`app/services/iam.py` 的 `get_principal()`。
其余代码只接收 `Principal(subject, org_id, roles, site_ids, permissions)` 这一个结构。

替换步骤：

1. 把 `get_principal()` 内解析 Bearer 的那几行换成真实 IAM 的校验/内省调用（HTTP 或 SDK 由 IAM 工单定）
2. 保持返回 `Principal`；`permissions` 里必须有 `commission.rule.edit`（写）与 `commission.rule.read`（读）
3. `roles` 里的 `group_admin` / `group_finance` 视为集团级；`site_admin` / `site_finance` 视为会所级
4. `site_ids` 填该用户可管理的会所；集团级角色不按会所限制

权限与范围判定集中在 `rules.py` 的 `_require_edit / _site_visible / _writable` 三个函数，
校验顺序是「权限 → 可见性（不可见一律 404，避免探测）→ 写范围」，与实际 IAM 对接后语义不变。

开发期内置桩：`Authorization: Bearer <token>`，token 表在 `app/services/stub_principals.py`
（`stub-group-admin` / `stub-site-admin-a` / `stub-site-admin-b` / `stub-reader`）。
也可以用 `X-IAM-Principal: {json}` 头直接传主体，`APP_ENV=production` 时该通道关闭。
这些是**虚构测试夹具**，不是凭证：它们只在本地起的实例里有意义，仓库里也不含任何真实令牌。

---

## 6. 与需求的差异（如实说明）

1. **辅助接口**：需求接口表只列了配置类 9 个接口 + reorder，但 AC1 要断言「active 版本不可改」，
   而进入 active 必须先经过 pending_approval。若不提供 `submit` / `approve` / 丢弃草稿三条最小状态推进接口，
   验收用例只能直接改库造状态。故补齐这三条，并在路由与本文档里标注「辅助」，不影响原接口契约。
2. **审批流本身**（谁审批、审批意见、驳回）不在本单范围，只实现了状态机最小闭环。
3. **BPM/事件通知**（发布后通知下游结算）不在本单范围，`published_at` / `published_by` 已落库供下游订阅。

---

## 7. 目录结构

```text
app/
  api/commission.py               路由（HTTP 层，仅做依赖装配与状态码）
  core/config.py                  环境变量读取
  core/errors.py                  ApiError + 统一错误信封 + 请求校验错误转字段路径
  db/base.py                      Base 与 id/org_id/site_id/时间戳/软删除 mixin
  db/models.py                    3 张业务表 + 状态枚举
  db/session.py                   engine/session 绑定
  schemas/rule_sets.py            请求 / 响应模型
  schemas/commission-rule-item.schema.json   规则行 JSON Schema（可单独下发给前端）
  services/rules.py               规则表 / 版本 / 规则行业务逻辑（两个 409 就在这里区分）
  services/lifecycle.py           版本状态推进
  services/validator.py           JSON Schema 校验与字段路径展开
  services/iam.py                 S2-IAM 对接点（桩）
  cli/seed.py                     虚构演示数据
  static/swagger/                 Swagger UI 静态资源（离线可用，见其中 NOTICE）
alembic/versions/0001_commission_rule_sets.py   初始迁移（PostgreSQL 16 / SQLite 双兼容）
tests/                            26 条接口用例
tools/make_evidence.py            生成 docs/checks 下的机器可读证据
tools/capture_openapi.py          OpenAPI 页面截图 + 路由清单
docs/checks/                      证据（ac-states.log、逐 AC json、pytest 日志、junit、路由表）
docs/screenshots/                 OpenAPI 截图
docs/DESIGN.md                    设计说明（状态机、单占用位、字段路径展开、鉴权顺序）
```

---

## 8. 实测数字

| 项 | 值 | 出处 |
| --- | --- | --- |
| 接口用例数 / 通过数（SQLite） | 26 / 26，耗时 3.41s | `docs/checks/pytest.log` 末行 |
| 接口用例数 / 通过数（PostgreSQL） | 26 / 26，耗时 91.38s | `docs/checks/pytest-postgres.log` 末行 |
| 测试文件数 | 2（`tests/conftest.py` + `tests/test_rule_sets_api.py`） | `docs/checks/pytest.log` |
| pytest 退出码 | 0（两种数据库都是） | 两行 `N passed` 即代表退出码 0 |
| OpenAPI 接口数 | 13（业务 12 + 探针 1） | `docs/checks/route-table.log` |
| OpenAPI Schema 数 | 16 | `docs/checks/openapi-ui.log` |
| 截图数 | 2（`docs/screenshots/openapi-docs.png` 524809 字节、`openapi-json.png` 791688 字节） | `docs/screenshots/` |
| 机器可读证据行数 | 21 条 AC 检查（AC1 7 / AC2 5 / AC3 5 / AC4 4）+ 2 条反向对照 | `docs/checks/ac-states.log` |
| 数据库表 | 3 张业务表（+ alembic_version），SQLite 与 PostgreSQL 各跑一次 | `docs/checks/alembic-migrate.log`、`alembic-postgres.log` |
| 迁移可逆性 | `downgrade base` 与再次 `upgrade head` 均退出码 0 | `docs/checks/alembic-migrate.log` |
| Python 文件 / 行数 | 30 个文件 / 3246 行（含测试与工具） | `find … | wc -l` 现算 |
| 证据文件数 | 18（`docs/checks/` 下） | `ls docs/checks | wc -l` |
