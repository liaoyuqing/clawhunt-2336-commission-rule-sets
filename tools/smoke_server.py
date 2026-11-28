"""Start the service the way the README says and probe the documented routes.

    python tools/smoke_server.py

Writes docs/checks/server-smoke.log with the status code of every probe, so the
"it really starts and answers" claim is verifiable as text rather than a
screenshot of a terminal.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECKS = ROOT / "docs" / "checks"
CHECKS.mkdir(parents=True, exist_ok=True)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def probe(url: str, headers: dict | None = None) -> tuple[int, str]:
    request = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.read().decode(errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode(errors="replace")


def main() -> int:
    port = free_port()
    env = {
        **os.environ,
        "APP_ENV": "local",
        "APP_DATABASE_URL": "sqlite+pysqlite:///" + str(ROOT / ".local" / "smoke.sqlite3"),
        "PYTHONPATH": str(ROOT),
    }
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=env, check=True,
                   stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable, "-m", "app.cli.seed"], cwd=ROOT, env=env, check=True,
                   stdout=subprocess.DEVNULL)
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=ROOT, env=env,
    )
    base = "http://127.0.0.1:" + str(port)
    lines = ["server smoke test", "port: ephemeral (chosen per run, not fixed)"]
    try:
        deadline = time.time() + 40
        while time.time() < deadline:
            try:
                if probe(base + "/healthz")[0] == 200:
                    break
            except Exception:
                time.sleep(0.3)
        else:
            print("server did not start")
            return 1

        group = {"Authorization": "Bearer stub-group-admin"}
        probes = [
            ("GET", "/healthz", None, 200),
            ("GET", "/openapi.json", None, 200),
            ("GET", "/docs", None, 200),
            ("GET", "/static/swagger/swagger-ui-bundle.js", None, 200),
            ("GET", "/api/admin/commission/rule-sets", group, 200),
            ("GET", "/api/admin/commission/rule-sets", None, 401),
        ]
        failures = 0
        for method, path, headers, expected in probes:
            status, body = probe(base + path, headers)
            ok = status == expected
            failures += 0 if ok else 1
            extra = ""
            if path.endswith("/rule-sets") and headers:
                payload = json.loads(body)
                extra = " | rule_sets=" + str(payload["page"]["total"])
                if payload["items"]:
                    extra += " active_version_no=" + str(payload["items"][0]["active_version_no"])
            lines.append(
                method + " " + path + " -> " + str(status) + " (expected " + str(expected) + ")" + extra
                + (" OK" if ok else " FAIL")
            )

        version_route = "/api/admin/commission/versions/" + "00000000-0000-0000-0000-000000000000"
        status, body = probe(base + version_route, group)
        lines.append("GET " + version_route + " -> " + str(status) + " (expected 404) body=" + body.strip()[:160])
        failures += 0 if status == 404 else 1

        lines.append("failures: " + str(failures))
        (CHECKS / "server-smoke.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
        for line in lines:
            print(line)
        return 0 if failures == 0 else 1
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:  # pragma: no cover
            server.kill()


if __name__ == "__main__":
    raise SystemExit(main())
