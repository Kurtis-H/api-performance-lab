"""Every metric the Grafana dashboard queries still exists (A12).

A metric renamed or dropped in the code leaves a dashboard panel empty, and
nothing fails: the panel just says "No data" until someone needs it. This reads
every PromQL query in monitoring/grafana/dashboards/, takes the metric names,
and checks the API's /metrics exposes each one. Metrics from other sources (k6
pushes its own) are listed and skipped.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import httpx

DASHBOARDS = Path(__file__).resolve().parents[2] / "monitoring" / "grafana" / "dashboards"
# Exposed by something other than the API.
NOT_THE_APIS = ("k6_",)
SUFFIXES = ("_bucket", "_count", "_sum", "_total", "_created")
METRIC = re.compile(r"\b([a-zA-Z_:][a-zA-Z0-9_:]*)\s*(?=\{|\[)")


def queries() -> list[str]:
    found: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, dict):
            if isinstance(node.get("expr"), str):
                found.append(node["expr"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    for path in sorted(DASHBOARDS.glob("*.json")):
        walk(json.loads(path.read_text()))
    return found


def family(name: str) -> str:
    """http_requests_total -> http_requests: the name in the exposition's # TYPE line."""
    for suffix in SUFFIXES:
        if name.endswith(suffix):
            return name.removesuffix(suffix)
    return name


def test_the_dashboard_has_queries() -> None:
    assert len(queries()) >= 8, "control: the dashboard's queries weren't found"


def test_every_metric_the_dashboard_queries_is_exposed(client: httpx.Client) -> None:
    exposed = client.get("/metrics").text
    types = set(re.findall(r"^# TYPE (\S+) ", exposed, flags=re.M))
    wanted = {
        name
        for expr in queries()
        for name in METRIC.findall(expr)
        if not name.startswith(NOT_THE_APIS) and name not in ("by", "sum", "rate")
    }
    missing = sorted(n for n in wanted if family(n) not in types and n not in types)
    assert wanted, "control: no metric names found in the queries"
    assert not missing, f"the dashboard queries metrics the API doesn't expose: {missing}"
