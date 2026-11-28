# 交付说明（PR #1）

本 PR 在 `main` 的完整实现之上补一个索引页，把四条验收标准的落点集中到一处，
方便验收人从 PR 页面直接跳到代码、测试与证据。

| AC | 代码 | 测试 | 证据 |
| --- | --- | --- | --- |
| AC1 active 版本写规则行返回 409 | `app/services/rules.py` → `_assert_draft()` | `tests/test_rule_sets_api.py::test_ac1_rule_rows_cannot_be_added_to_an_active_version`、`::test_ac1_active_version_also_refuses_patch_delete_and_reorder` | `docs/checks/ac1-active-version-409.json`、`docs/checks/ac-states.log`（AC1 共 7 行） |
| AC2 copy_from_version_id 复制一致 | `app/services/rules.py` → `create_version()` | `::test_ac2_copy_reproduces_row_count_and_content`、`::test_ac2_copy_of_another_rule_set_is_refused` | `docs/checks/ac2-copy-verification.json`（源 3 行 / 副本 3 行 / `rows_identical: true`） |
| AC3 已有 draft 时再建草稿返回 409 | `app/services/rules.py` → `create_version()` + 唯一约束 `uq_version_rule_set_open_slot` | `::test_ac3_second_draft_is_refused_with_409` 等 3 条 + `::test_ac1_and_ac3_are_different_conflicts` | `docs/checks/ac3-second-draft-409.json`、`ac-states.log`（AC3 共 5 行） |
| AC4 校验失败返回 JSON 字段路径 | `app/services/validator.py` + `app/schemas/commission-rule-item.schema.json` | `::test_ac4_validation_failure_returns_json_field_paths` 等 4 条 | `docs/checks/ac4-field-paths.json`、`ac-states.log`（AC4 共 4 行） |

两个 409 的区分（`VERSION_NOT_EDITABLE` 与 `VERSION_OPEN_EXISTS`）见 `docs/DESIGN.md` 的
「Version state machine」一节，机器可读对照见 `docs/checks/ac3-second-draft-409.json` 的
`plain_attempt` / `copy_attempt` 两个键，以及 `ac-states.log` 里
`AC3|AC1 code != AC3 code|...` 那一行。

复跑：

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q                 # 预期 26 passed
python tools/make_evidence.py       # 重新生成 docs/checks/*
python tools/capture_openapi.py     # 重新生成 docs/screenshots/*
```
