"""JSON Schema validation of rule rows.

The schema is a real file (app/schemas/commission-rule-item.schema.json) so the
same document can be published to the front end; validation failures are turned
into JSON field paths (for example $.tiers[0].rate_bp) that the caller can map
back onto the form field that produced them.

Two JSON Schema keywords report their problem on the *object* rather than on the
offending member: "required" and "additionalProperties".  Both are expanded here
to the member's own path, because a form needs to highlight the missing or
unexpected input, not its parent.
"""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path

import jsonschema

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schemas" / "commission-rule-item.schema.json"

#: bound on how many individual errors are reported back (a malformed body can
#: otherwise produce hundreds of messages)
MAX_REPORTED_ERRORS = 20


@lru_cache(maxsize=1)
def load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _validator() -> jsonschema.Draft202012Validator:
    return jsonschema.Draft202012Validator(load_schema())


def json_path(absolute_path) -> str:
    """jsonschema gives a deque of keys; render it as a JSONPath."""
    out = "$"
    for part in absolute_path:
        if isinstance(part, int):
            out += "[" + str(part) + "]"
        elif isinstance(part, str) and part.isidentifier():
            out += "." + part
        else:
            out += "[" + repr(part) + "]"
    return out


def _expand(error: jsonschema.ValidationError) -> list[tuple[tuple, str]]:
    """Return [(path_tuple, message)] with object level errors pushed to the member."""
    base = tuple(error.absolute_path)
    if error.validator == "required":
        declared = set(error.validator_value or ())
        present = set(error.instance or ())
        missing = sorted(declared - present)
        if missing:
            return [(base + (name,), "required property is missing") for name in missing]
    if error.validator == "additionalProperties":
        if isinstance(error.schema, dict) and "properties" in error.schema:
            allowed = set(error.schema.get("properties") or ())
            extra = [key for key in (error.instance or ()) if key not in allowed]
            if extra:
                return [
                    (base + (key,), "property is not allowed by the rule schema") for key in sorted(extra)
                ]
    return [(base, error.message)]


def validate_rule(rule: dict) -> list[dict]:
    """Return a list of {path, message, kind} problems; empty means valid."""
    problems: list[dict] = []
    raw: list[jsonschema.ValidationError] = list(_validator().iter_errors(rule))
    expanded: list[tuple[str, int, str, str]] = []
    for error in raw:
        schema_path = json_path(error.absolute_schema_path)
        for index, (path_tuple, message) in enumerate(_expand(error)):
            expanded.append((json_path(path_tuple), index, message, schema_path))
    expanded.sort(key=lambda row: row[0])
    seen: set[str] = set()
    for path, _index, message, schema_path in expanded:
        if path in seen:
            continue
        seen.add(path)
        problems.append({"path": path, "message": message, "kind": "json_schema", "schema_path": schema_path})
        if len(problems) >= MAX_REPORTED_ERRORS:
            break
    return problems


def payload_hash(rule: dict) -> str:
    """Stable hash used for copy verification and audit."""
    canonical = json.dumps(rule, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
