# 评审速查

给验收人的一页纸：从哪条命令开始、每个结论在哪一行能核对。

## 四条命令

```bash
python -m pip install -r requirements-dev.txt     # 装依赖，退出码 0
python -m pytest -q                               # 26 passed
python tools/make_evidence.py                     # 重新生成 docs/checks/*
python tools/check_refs.py                        # missing: none
```

## 三条文本证据（不打开图片也能核对）

| 文件 | 末行 | 说明 |
| --- | --- | --- |
| `docs/checks/pytest.log` | `26 passed, 1 warning in 3.41s` | 用例原始输出 |
| `docs/checks/ac-states.log` | 23 行 AC 检查 + 1 行接口计数 | 期望值 / 实测值逐行对照 |
| `docs/checks/server-smoke.log` | `failures: 0` | 起服务后逐个探测路由 |

## 一处容易误读的地方

AC1 与 AC3 都返回 409，但成因不同：

- AC1 是**这个版本不能改**（它已 active），机器码 `VERSION_NOT_EDITABLE`
- AC3 是**这张表不能同时有两个在编版本**（已有 draft），机器码 `VERSION_OPEN_EXISTS`

两者的机器可读对照在 `docs/checks/ac3-second-draft-409.json` 的 `plain_attempt` 与
`copy_attempt` 两个键里，以及 `ac-states.log` 中 `AC3|AC1 code != AC3 code` 那一行。

## 辅助接口

除需求接口表里的 9 个接口外，另有 3 个状态推进接口（`submit` / `approve` / `DELETE version`）
与 1 个存活探针，原因写在 `docs/DESIGN.md` 的「Why three auxiliary endpoints」一节：
没有它们，验收用例只能直接改数据库来造出 active 与 pending_approval 状态。
