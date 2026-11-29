"""Tracing: what a trace shows, how it joins a caller's trace, what it keeps out.

Each test runs its own app with an in-memory span exporter, so it reads the
exact spans one request produced.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind, StatusCode
from sqlalchemy import Engine

from app.config import Settings
from app.keys import hash_key
from app.main import create_app
from app.seed import user_key

BUYER = user_key(258)


@pytest.fixture
def traced(settings: Settings, engine: Engine) -> Iterator[tuple[TestClient, InMemorySpanExporter]]:
    exporter = InMemorySpanExporter()
    with TestClient(create_app(settings, span_exporter=exporter)) as api:
        exporter.clear()  # startup's own spans, if any
        yield api, exporter


def request_span(spans: tuple[ReadableSpan, ...]) -> ReadableSpan:
    [server] = [s for s in spans if s.kind == SpanKind.SERVER]
    return server


def queries(spans: tuple[ReadableSpan, ...]) -> list[ReadableSpan]:
    return [s for s in spans if s.kind == SpanKind.CLIENT]


def test_a_request_is_one_trace_with_a_span_per_query(
    traced: tuple[TestClient, InMemorySpanExporter],
) -> None:
    api, exporter = traced
    response = api.get("/events", params={"limit": 10})
    assert response.status_code == 200
    spans = exporter.get_finished_spans()

    server = request_span(spans)
    assert server.name == "GET /events"
    assert server.attributes is not None
    assert server.attributes["http.route"] == "/events"
    assert server.attributes["http.response.status_code"] == 200
    # The trace id is handed back, so a slow request can be looked up.
    assert response.headers["X-Trace-Id"] == format(server.context.trace_id, "032x")

    sql = queries(spans)
    # The same count the query budget sees, each a child of the request.
    assert len(sql) == int(response.headers["X-DB-Queries"]) == server.attributes["db.query_count"]
    assert {s.parent.span_id for s in sql if s.parent} == {server.context.span_id}
    assert all(s.context.trace_id == server.context.trace_id for s in sql)
    assert any(s.name == "SELECT events" for s in sql)


@pytest.mark.catches_n_plus_one
def test_the_events_page_trace_shows_no_query_per_event(
    traced: tuple[TestClient, InMemorySpanExporter],
) -> None:
    # With the N+1, a page of 20 events is 22 query spans: one per event shows
    # up in the trace as a long ladder of identical SELECTs.
    api, exporter = traced
    assert api.get("/events", params={"limit": 20}).status_code == 200
    sql = queries(exporter.get_finished_spans())
    assert len(sql) <= 3, [s.name for s in sql]


def test_a_callers_trace_is_continued(traced: tuple[TestClient, InMemorySpanExporter]) -> None:
    api, exporter = traced
    trace_id = "4bf92f3577b34da6a3ce929d0e0e4736"
    parent = "00f067aa0ba902b7"
    response = api.get("/events", headers={"traceparent": f"00-{trace_id}-{parent}-01"})
    server = request_span(exporter.get_finished_spans())
    assert format(server.context.trace_id, "032x") == trace_id
    assert server.parent is not None and format(server.parent.span_id, "016x") == parent
    assert response.headers["X-Trace-Id"] == trace_id


def test_a_bad_traceparent_starts_a_new_trace(
    traced: tuple[TestClient, InMemorySpanExporter],
) -> None:
    api, exporter = traced
    response = api.get("/events", headers={"traceparent": "not-a-trace\x7f"})
    assert response.status_code == 200
    server = request_span(exporter.get_finished_spans())
    assert server.parent is None
    assert len(response.headers["X-Trace-Id"]) == 32


def test_spans_never_hold_an_api_key_or_query_values(
    traced: tuple[TestClient, InMemorySpanExporter],
) -> None:
    # An authenticated request looks the key's hash up in SQL. The span keeps
    # the statement's placeholder, never the hash or the key.
    api, exporter = traced
    response = api.get("/orders", headers={"X-API-Key": BUYER})
    assert response.status_code == 200, response.text
    spans = exporter.get_finished_spans()
    everything = repr([(s.name, dict(s.attributes or {})) for s in spans])
    assert BUYER not in everything
    assert hash_key(BUYER) not in everything
    assert "%(" in everything  # the statements are there, with placeholders


def test_routes_are_recorded_as_templates_not_ids(
    traced: tuple[TestClient, InMemorySpanExporter],
) -> None:
    api, exporter = traced
    api.get("/events/1")
    server = request_span(exporter.get_finished_spans())
    assert server.name == "GET /events/{event_id}"


def test_a_client_error_is_not_a_failed_span(
    traced: tuple[TestClient, InMemorySpanExporter],
) -> None:
    api, exporter = traced
    response = api.get("/events/does-not-exist")
    assert response.status_code == 422  # a client error isn't a failed span
    assert request_span(exporter.get_finished_spans()).status.status_code != StatusCode.ERROR


def test_tracing_is_off_unless_configured(settings: Settings, engine: Engine) -> None:
    with TestClient(create_app(settings)) as api:
        response = api.get("/events", params={"limit": 1})
    assert response.status_code == 200
    assert "X-Trace-Id" not in response.headers
