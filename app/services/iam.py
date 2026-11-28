"""S2-IAM integration point.

The real IAM service is delivered by another work order, so this module ships a
stub.  Swap get_principal() for the real client (see README, section
"S2-IAM integration point") and nothing else in the code base has to change: the
rest of the application only ever sees a Principal.

Two credential forms are accepted:

* Authorization: Bearer <token> mapped through IAM_STUB_PRINCIPALS (JSON
  object, token -> principal).  This is the integration path.
* X-IAM-Principal: <json> - development only, refused when APP_ENV is
  "production" so a deployed instance cannot be impersonated with a header.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Request

from app.core.errors import forbidden, unauthorized

GROUP_ADMIN_ROLES = frozenset({"group_admin", "group_finance"})
SITE_ADMIN_ROLES = frozenset({"site_admin", "site_finance"})


@dataclass(frozen=True, slots=True)
class Principal:
    subject: str
    org_id: str
    roles: tuple[str, ...] = ()
    #: sites the principal may touch; group roles are not limited by it
    site_ids: tuple[str, ...] = ()
    permissions: tuple[str, ...] = ()
    display_name: str = ""

    def has_permission(self, code: str) -> bool:
        return code in self.permissions

    @property
    def is_group_level(self) -> bool:
        return bool(GROUP_ADMIN_ROLES.intersection(self.roles))

    @property
    def is_site_level(self) -> bool:
        return bool(SITE_ADMIN_ROLES.intersection(self.roles))


def _principal_from_mapping(raw: dict) -> Principal:
    return Principal(
        subject=str(raw.get("sub") or raw.get("subject") or "unknown"),
        org_id=str(raw.get("org_id") or ""),
        roles=tuple(raw.get("roles") or ()),
        site_ids=tuple(str(s) for s in (raw.get("site_ids") or ())),
        permissions=tuple(raw.get("permissions") or ()),
        display_name=str(raw.get("name") or ""),
    )


def _stub_registry() -> dict[str, dict]:
    raw = os.environ.get("IAM_STUB_PRINCIPALS")
    if not raw:
        from app.services.stub_principals import DEFAULT_PRINCIPALS

        return DEFAULT_PRINCIPALS
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("IAM_STUB_PRINCIPALS must be a JSON object of token -> principal")
    return data


def resolve_token(token: str) -> Principal | None:
    entry = _stub_registry().get(token)
    if entry is None:
        return None
    return _principal_from_mapping(entry)


async def get_principal(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
    x_iam_principal: Annotated[str | None, Header()] = None,
) -> Principal:
    if authorization and authorization.lower().startswith("bearer "):
        principal = resolve_token(authorization.split(" ", 1)[1].strip())
        if principal is None:
            raise unauthorized("bearer token is not recognised by the IAM stub")
        return principal

    if x_iam_principal and os.environ.get("APP_ENV", "local") != "production":
        try:
            return _principal_from_mapping(json.loads(x_iam_principal))
        except (ValueError, TypeError) as exc:  # pragma: no cover - defensive
            raise unauthorized("X-IAM-Principal must be a JSON object") from exc

    raise unauthorized()


CurrentPrincipal = Annotated[Principal, Depends(get_principal)]


def require_permission(principal: Principal, code: str = "commission.rule.edit") -> None:
    if code not in principal.permissions:
        raise forbidden(
            "IAM_PERMISSION_DENIED",
            "principal lacks permission " + code,
            context={"required_permission": code, "subject": principal.subject},
        )
