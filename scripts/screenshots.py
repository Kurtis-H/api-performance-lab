"""Screenshots of the running stack for the README: Grafana, Jaeger, the API docs.

Run by .github/workflows/screenshots.yml against `docker compose up`. Each
picture is saved under docs/screenshots/ and printed to the log as base64
between BEGIN/END lines, so it can be copied out of the run.

    python scripts/screenshots.py fixed     # dashboard, API docs, a fixed trace
    python scripts/screenshots.py n_plus_one  # the same trace with the N+1 on
"""

from __future__ import annotations

import base64
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

API = "http://localhost:8000"
GRAFANA = "http://localhost:3000"
JAEGER = "http://localhost:16686"
OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"


def trace_of_events_page() -> str:
    """Load a page of events and return the request's trace id."""
    with urllib.request.urlopen(f"{API}/events?limit=20") as response:  # noqa: S310 - local stack
        trace_id = response.headers["X-Trace-Id"]
    if not trace_id:
        raise SystemExit("No X-Trace-Id: is tracing on (OTEL_EXPORTER_OTLP_ENDPOINT)?")
    return str(trace_id)


def save(page: Page, name: str) -> None:
    path = OUT / f"{name}.png"
    page.screenshot(path=path)
    print(f"BEGIN {name}")
    print(base64.b64encode(path.read_bytes()).decode())
    print(f"END {name}")


def wait_for_trace(page: Page, trace_id: str) -> None:
    for _ in range(30):
        page.goto(f"{JAEGER}/trace/{trace_id}")
        page.wait_for_timeout(1500)
        if page.get_by_text("GET /events").count():
            return
        time.sleep(1)
    raise SystemExit(f"Jaeger never showed trace {trace_id}")


def main(mode: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        if mode == "fixed":
            page.goto(f"{GRAFANA}/d/booking-api?orgId=1&from=now-10m&to=now&kiosk")
            page.wait_for_timeout(8000)  # panels query Prometheus after the page loads
            save(page, "grafana-dashboard")

            page.goto(f"{API}/docs")
            page.get_by_text("Booking API").first.wait_for()
            page.wait_for_timeout(1500)
            save(page, "api-docs")

            trace = trace_of_events_page()
            wait_for_trace(page, trace)
            save(page, "trace-events-fixed")
        else:
            trace = trace_of_events_page()
            wait_for_trace(page, trace)
            save(page, "trace-events-n-plus-one")
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "fixed")
