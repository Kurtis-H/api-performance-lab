"""Tracing with OpenTelemetry: a span per request, a child span per SQL query.

Off unless OTEL_EXPORTER_OTLP_ENDPOINT is set (or a test passes an exporter),
so it costs nothing when unused. When on, every response carries X-Trace-Id,
and a caller's W3C `traceparent` header is continued, so a trace started in
the website or a load test runs on through the API.

What a span never holds, because traces are often kept longer and shown to
more people than the database:

* SQL parameter values. The statement is recorded as SQLAlchemy sent it,
  with placeholders (`WHERE api_key_hash = %(hash)s`), never the values,
  which include API key hashes and buyers' details.
* Request headers or bodies, so no API key or buyer input. Only the method,
  route template (`/orders/{order_id}`, not the id) and status are recorded.
"""

from __future__ import annotations

import re
from typing import Any

from opentelemetry import context, trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
)
from opentelemetry.trace import Span, SpanKind, Status, StatusCode, Tracer
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from sqlalchemy import Engine, event

SERVICE = "booking-api"
propagator = TraceContextTextMapPropagator()

_TABLE = re.compile(r"\b(?:FROM|INTO|UPDATE|JOIN)\s+\"?([a-z_]+)", re.IGNORECASE)


def make_provider(endpoint: str, exporter: SpanExporter | None = None) -> TracerProvider | None:
    """A provider for this app, or None when tracing is off.

    Each app gets its own provider rather than the process-wide one, so tests
    can run several apps, each with its own exporter.
    """
    if exporter is None and not endpoint:
        return None
    provider = TracerProvider(resource=Resource.create({"service.name": SERVICE}))
    if exporter is not None:
        provider.add_span_processor(SimpleSpanProcessor(exporter))
    else:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint.rstrip("/") + "/v1/traces"))
        )
    return provider


def query_name(statement: str) -> str:
    """ "SELECT seats", "UPDATE orders": the operation and its first table."""
    operation = statement.lstrip().split(None, 1)[0].upper() if statement.strip() else "SQL"
    table = _TABLE.search(statement)
    return f"{operation} {table.group(1)}" if table else operation


def trace_queries(engine: Engine, tracer: Tracer) -> None:
    """A child span for each SQL statement run inside a traced operation.

    Statements outside one (startup, migrations) aren't traced: they'd each
    be a trace of their own and bury the requests.
    """

    def before(
        conn: Any, cursor: Any, statement: str, parameters: Any, ctx: Any, many: bool
    ) -> None:
        if not trace.get_current_span().is_recording():
            return
        span = tracer.start_span(
            query_name(statement),
            kind=SpanKind.CLIENT,
            attributes={
                "db.system.name": "postgresql",
                "db.query.text": statement,  # placeholders only, never the values
            },
        )
        conn.info.setdefault("otel_spans", []).append(span)

    def after(conn: Any, *_: Any) -> None:
        spans: list[Span] = conn.info.get("otel_spans", [])
        if spans:
            spans.pop().end()

    def failed(exception_context: Any) -> None:
        conn = exception_context.connection
        spans: list[Span] = conn.info.get("otel_spans", []) if conn is not None else []
        if spans:
            span = spans.pop()
            error = exception_context.original_exception
            span.set_status(Status(StatusCode.ERROR, type(error).__name__))
            span.set_attribute("error.type", type(error).__name__)
            span.end()

    event.listen(engine, "before_cursor_execute", before)
    event.listen(engine, "after_cursor_execute", after)
    event.listen(engine, "handle_error", failed)


def incoming(headers: Any) -> context.Context:
    """The caller's trace context from `traceparent`, if it sent a valid one."""
    return propagator.extract({"traceparent": headers.get("traceparent", "")})
