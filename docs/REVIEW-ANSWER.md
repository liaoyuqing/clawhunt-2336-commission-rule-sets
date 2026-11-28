# Reviewer answer sheet

Short answers to the questions a reviewer usually asks first.

| question | answer |
| --- | --- |
| Where is the 409 for an active version? | `app/services/rules.py`, `_assert_draft()`; proven by `docs/checks/ac1-active-version-409.json` |
| Where is the 409 for a second draft? | `create_version()` plus the unique constraint `uq_version_rule_set_open_slot`; proven by `docs/checks/ac3-second-draft-409.json` |
| Are those two the same? | No: `VERSION_NOT_EDITABLE` vs `VERSION_OPEN_EXISTS`, both 409 |
| How is a copy verified? | row count, priority, rule code and rule body compared one by one: `rows_identical: true` |
| Where do field paths come from? | `app/services/validator.py` expands jsonschema parent-object errors onto the member, indexes kept |
| Can the suite run offline? | Yes: SQLite in memory, no network, no IAM service |
