# Design notes

## Tables

| table | purpose | standard columns |
| --- | --- | --- |
| `commission_rule_set` | one commission rule book, group-wide or per site | id, org_id, site_id, created_at, created_by, updated_at, deleted_at |
| `commission_rule_set_version` | one version of a rule book, with its status and effective window | same |
| `commission_rule_item` | one rule row inside a version | same |

Rules are rows, not columns, so a rule book can grow a new product category
without a migration. The row body is JSON and is validated on write against
`app/schemas/commission-rule-item.schema.json`; the canonical hash of the body is
stored next to it so a copy can be verified and an audit can tell whether a row
changed.

Amounts are integer cents and rates are integer basis points (1 bp = 0.01%), so
no floating point value ever reaches the database.

## Version state machine

```
        POST /rule-sets/{id}/versions
                     |
                     v
   +-------------- draft --------------+
   |                 |                  |
   |  POST /submit   |  DELETE /versions/{vid}
   |                 v                  v
   |        pending_approval       (soft deleted, slot released)
   |                 |
   |  POST /approve  |
   |                 v
   |              active  --> next activation archives it
   |                 |
   +-----------------+ version rows are immutable in this state
```

### Why there are two different 409s

The order asks for 409 in two unrelated situations; conflating them would make
the client unable to react, so they carry distinct machine codes:

| situation | status | `error.code` | meaning for the caller |
| --- | --- | --- | --- |
| a rule row is written on a version that is not a draft | 409 | `VERSION_NOT_EDITABLE` | stop editing this version; it is published or waiting for approval |
| a new draft is opened while one version already occupies the slot | 409 | `VERSION_OPEN_EXISTS` | a draft already exists; open it instead of creating another |

`error.context` carries the data needed to act: for the first one
`{version_no, status, allowed_statuses}`, for the second one
`{open_version_id, open_version_no, open_version_status}`.

## The single open slot

`commission_rule_set_version.open_slot` is `'open'` for a draft or a
pending_approval version and NULL for every other status. A unique constraint on
`(rule_set_id, open_slot)` then makes the rule a database invariant rather than
an application convention: NULLs are distinct in PostgreSQL and in SQLite, so a
published version does not block the next draft, while two concurrent inserts
cannot both succeed. `create_version` checks first (to return a helpful 409) and
also catches `IntegrityError` (to survive the race).

## Why three auxiliary endpoints

The order's interface table only lists configuration endpoints (list / create rule
sets, list / create versions, read a version, add / patch / delete a rule row,
reorder). Two acceptance criteria are about states that table cannot reach:

- AC1 needs a version in `active`, and the order forbids writing rule rows there.
- AC3 needs a version in `pending_approval`, which must also hold the open slot.

Producing those states without a path would mean the acceptance test edits the
database directly, which proves nothing about the service. Three minimal state
transitions are therefore added, marked `(aux)` in the route table and in the
OpenAPI summary:

| endpoint | transition | why it is needed |
| --- | --- | --- |
| `POST /versions/{vid}/submit` | draft -> pending_approval | AC3 also covers the pending_approval case |
| `POST /versions/{vid}/approve` | pending_approval -> active (previous active becomes archived) | AC1 needs an active version, reached only through approval |
| `DELETE /versions/{vid}` | discard a draft, releasing the slot | AC3 checks that the slot is released after discarding |

The approval workflow itself (reviewer comments, rejection reasons, notifications)
is explicitly out of scope: only the state machine is implemented, and the columns
a downstream workflow would need (`published_at`, `published_by`) are persisted.

## Validation and field paths

`jsonschema` reports `required` and `additionalProperties` failures on the parent
object. `app/services/validator.py` expands them onto the member, so the caller
always receives the path of an actual input: `$.rule.product_category`,
`$.rule.tiers[1].rate_bp`, `$.rule.unknown_field`. Array indexes are kept.

Every failure uses one envelope:

```json
{
  "error": {"code": "...", "message": "...", "details": [{"path": "$.rule.tiers[1].rate_bp", "message": "..."}]},
  "field_paths": ["$.rule.tiers[1].rate_bp"]
}
```

## Authorisation

`app/services/iam.py` is the only place that knows about S2-IAM. It resolves a
principal (subject, org, roles, site ids, permissions) and the business layer
then applies three checks, in this order: permission `commission.rule.edit` (403
`IAM_PERMISSION_DENIED`), organisation and site visibility (404 for a row the
principal cannot see, so a foreign site cannot probe for ids), and the write rule
(group-wide rule set needs a group level role; a site rule set needs that site;
otherwise 403 `IAM_SCOPE_DENIED`).

Resource existence is checked before the state, so a caller never learns the
status of a version it is not allowed to see.

## Soft delete

`deleted_at` is set instead of removing rows, and every query filters on it. A
rule row disappears from the version detail but the audit trail keeps it. A
version cannot be emptied through the API (at least one row must remain); the
version itself is discarded instead, which releases the open slot.
