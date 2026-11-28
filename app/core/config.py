"""Runtime configuration.

Every value is read from the process environment (never from a file that is
committed to the repository).  See .env.example for the full list of names.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field


DEFAULT_DATABASE_URL = "sqlite+pysqlite:///./.local/commission.sqlite3"


@dataclass(slots=True)
class Settings:
    database_url: str = DEFAULT_DATABASE_URL
    echo_sql: bool = False
    app_env: str = "local"
    # Token -> principal mapping for the S2-IAM stub (JSON string).
    iam_stub_principals: str | None = None
    # Number of days a copy of an existing version stays editable before the
    # draft is considered stale (surfaced in the version list, not enforced).
    draft_stale_days: int = 14

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=os.environ.get("APP_DATABASE_URL", DEFAULT_DATABASE_URL),
            echo_sql=os.environ.get("APP_ECHO_SQL", "0").lower() in {"1", "true", "yes"},
            app_env=os.environ.get("APP_ENV", "local"),
            iam_stub_principals=os.environ.get("IAM_STUB_PRINCIPALS"),
            draft_stale_days=int(os.environ.get("APP_DRAFT_STALE_DAYS", "14")),
        )

    def principal_registry(self) -> dict[str, dict]:
        raw = self.iam_stub_principals
        if not raw:
            return {}
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("IAM_STUB_PRINCIPALS must be a JSON object")
        return data
