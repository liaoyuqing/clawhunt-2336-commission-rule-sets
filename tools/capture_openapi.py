"""Screenshot the generated OpenAPI page.

    python tools/capture_openapi.py

Starts the app with uvicorn on an ephemeral port, opens the two documentation
pages with Playwright (Chromium), writes PNG files under docs/screenshots/ and
records the PNG size plus the number of documented operations in
docs/checks/openapi-ui.log so the evidence is readable without opening the
image.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import urllib.request

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "docs" / "screenshots"
SHOTS.mkdir(parents=True, exist_ok=True)
CHECKS = ROOT / "docs" / "checks"
CHECKS.mkdir(parents=True, exist_ok=True)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_for(url: str, timeout: float = 40.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except Exception:
            time.sleep(0.3)
    raise RuntimeError("server did not start: " + url)


def main() -> int:
    port = free_port()
    env = {
        **os.environ,
        "APP_ENV": "local",
        "APP_DATABASE_URL": "sqlite+pysqlite:///" + str(ROOT / ".local" / "openapi.sqlite3"),
        "PYTHONPATH": str(ROOT),
    }
    subprocess.run([sys.executable, "-m", "app.cli.seed"], cwd=ROOT, env=env, check=True)
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=ROOT,
        env=env,
    )
    base = "http://127.0.0.1:" + str(port)
    try:
        wait_for(base + "/healthz")
        spec = json.loads(urllib.request.urlopen(base + "/openapi.json", timeout=10).read().decode("utf-8"))

        from playwright.sync_api import sync_playwright

        lines: list[str] = []
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1500, "height": 2400}, device_scale_factor=2)
            page.goto(base + "/docs", wait_until="networkidle")
            page.wait_for_selector(".opblock-tag", timeout=30000)
            time.sleep(1.0)
            # Swagger UI starts with every tag collapsed; open them all so the
            # screenshot shows the operations, not just the section headers.
            for _ in range(3):
                for tag in page.query_selector_all(".opblock-tag"):
                    if tag.get_attribute("data-is-open") == "true":
                        continue
                    tag.click()
                    time.sleep(0.25)
                visible = page.eval_on_selector_all(
                    ".opblock", "els => els.filter(e => e.offsetParent !== null).length"
                )
                if visible >= 13:
                    break
                time.sleep(0.5)
            time.sleep(1.2)
            visible = page.eval_on_selector_all(
                ".opblock", "els => els.filter(e => e.offsetParent !== null).length"
            )
            assert visible >= 13, "only " + str(visible) + " operations rendered"
            docs_path = SHOTS / "openapi-docs.png"
            page.screenshot(path=str(docs_path), full_page=True)
            lines.append("docs page | " + docs_path.name + " | " + str(docs_path.stat().st_size) + " bytes")

            detail = base + "/docs#/commission-rule-sets/" if False else base + "/docs"
            page2 = browser.new_page(viewport={"width": 1500, "height": 1400}, device_scale_factor=2)
            page2.goto(base + "/openapi.json", wait_until="domcontentloaded")
            time.sleep(0.8)
            json_path = SHOTS / "openapi-json.png"
            page2.screenshot(path=str(json_path), full_page=False)
            lines.append("openapi.json | " + json_path.name + " | " + str(json_path.stat().st_size) + " bytes")

            ops = 0
            for path, methods in spec["paths"].items():
                for method, op in methods.items():
                    ops += 1
                    lines.append(
                        "operation | "
                        + method.upper()
                        + " "
                        + path
                        + " | "
                        + op.get("summary", "")
                        + " | responses="
                        + ",".join(sorted(op.get("responses", {})))
                    )
            (CHECKS / "openapi-ui.log").write_text(
                "\n".join(
                    [
                        "OpenAPI UI capture",
                        "title: " + spec["info"]["title"],
                        "version: " + spec["info"]["version"],
                        "operations: " + str(ops),
                        "schemas: " + str(len(spec.get("components", {}).get("schemas", {}))),
                        "",
                    ]
                    + lines
                )
                + "\n",
                encoding="utf-8",
            )
            browser.close()
        print("operations:", ops)
        for line in lines:
            print(" ", line)
        return 0
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:  # pragma: no cover
            server.kill()


if __name__ == "__main__":
    raise SystemExit(main())
