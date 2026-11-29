"""Booking API: events, seats and orders, with switchable performance problems.

Search this file for ``settings.has(`` to see each problem next to its fix.
"""

import functools
import math
import smtplib
import time
from collections import Counter as Tally
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, ParamSpec, TypeVar

from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from opentelemetry.sdk.trace.export import SpanExporter
from opentelemetry.trace import SpanKind, Status, StatusCode
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from sqlalchemy import Engine, case, delete, func, or_, select, text, update
from sqlalchemy import exc as sa_exc
from sqlalchemy.orm import Session, aliased, sessionmaker
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.routing import Match

from app import auth, mail, shop, tracing
from app import flags as feature_flags
from app.cache import TTLCache
from app.config import Settings
from app.db import (
    AuthSession,
    Event,
    Order,
    OrderItem,
    OrderProduct,
    Product,
    PromoCode,
    QueryCounter,
    Seat,
    SeatHold,
    SupportAudit,
    User,
    current_counter,
    init_db,
    make_engine,
    make_sessionmaker,
)
from app.keys import hash_key
from app.ratelimit import RateLimiter
from app.reference import new_reference, normalize, safe_target
from app.rules import CANCEL_WINDOW
from app.schemas import (
    MAX_JSON_INT,
    ROW_LETTERS,
    AccountOut,
    AuditEntryOut,
    AuditPage,
    EventCreated,
    EventIn,
    EventOut,
    EventPage,
    EventStats,
    FlagIn,
    FlagOut,
    HealthOut,
    HoldIn,
    HoldOut,
    LoginIn,
    OrderIn,
    OrderItemOut,
    OrderOut,
    OrderPage,
    OrderProductOut,
    PasswordChangeIn,
    Problem,
    ProductIn,
    ProductOut,
    PromoIn,
    Quote,
    RegisterIn,
    SeatOut,
    SeatPage,
    SessionOut,
    SimpleEventIn,
    SupportBuyer,
    SupportBuyerOut,
    SupportCancelIn,
    SupportHoldOut,
    SupportOrderOut,
    SupportOrderSummary,
)

MAX_PAGE = 100
DEFAULT_PAGE = 20
MAX_ID = 2**31 - 1  # ids are Postgres integers; larger values would be a 500

# ------------------------------------------------------------------- metrics
# Module level so creating several apps in one process (tests) doesn't
# register the same metric twice.

HTTP_REQUESTS = Counter("http_requests_total", "HTTP requests", ["method", "route", "status"])
HTTP_LATENCY = Histogram(
    "http_request_duration_seconds",
    "Request latency",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
DB_QUERIES = Histogram(
    "db_queries_per_request",
    "SQL statements run per request",
    ["route"],
    buckets=(1, 2, 3, 5, 10, 20, 50, 100, 250),
)
STATS_RECOMPUTES = Counter("stats_recomputes_total", "Times the event stats report was computed")
DEBUG_BUFFER_ENTRIES = Gauge("debug_buffer_entries", "Seat maps held in the debug buffer")
ORDERS_CREATED = Counter("orders_created_total", "Orders placed")
ORDER_CONFLICTS = Counter("order_conflicts_total", "Orders refused because a seat was taken")
RATE_LIMITED = Counter("rate_limited_total", "Requests refused by the rate limiter")
AUTH_THROTTLED = Counter(
    "auth_throttled_total", "Requests refused after too many failed authentications"
)
LOGIN_FAILURES = Counter("login_failures_total", "Sign-ins refused for a wrong email or password")
BUYER_CAP_HIT = Counter("buyer_cap_refusals_total", "Orders refused by the per-buyer seat cap")
PROMO_USES = Counter("promo_uses_total", "Orders placed with a promo code")
REFUNDS = Counter("refunds_total", "Orders cancelled and refunded")
HOLD_LIMIT_HIT = Counter("hold_limit_refusals_total", "Holds refused by the hold time limit")
PROMO_GUESSES_BLOCKED = Counter(
    "promo_guesses_blocked_total", "Promo codes refused because too many were tried"
)
HOLDS_PLACED = Counter("holds_placed_total", "Seat holds placed or replaced")
HOLD_CONFLICTS = Counter(
    "hold_conflicts_total", "Holds and orders refused because another buyer held a seat"
)
DB_UNAVAILABLE = Counter(
    "db_unavailable_total", "Requests answered 503 because the database failed or timed out"
)

# Database failures that say nothing about the request itself: the database
# is unreachable, dropped the connection, or hit a time limit (resilience-lab
# RL-01, RL-02). They're answered 503 with Retry-After, not 500.
DATABASE_UNAVAILABLE_ERRORS = (
    sa_exc.OperationalError,
    sa_exc.InterfaceError,
    sa_exc.DisconnectionError,
    sa_exc.TimeoutError,
)
DB_RETRY_AFTER_SECONDS = 5

AUTH_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {
        "model": Problem,
        "description": "Not signed in, an ended session, or an unknown API key",
    },
    429: {"model": Problem, "description": "Rate limit exceeded"},
}
NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"model": Problem}}
# Available seats of one event: for sale, minus those someone holds (an
# unexpired hold on a seat still for sale). Holds are few, so subtracting them
# is cheap, and counting the seats stays an index-only scan.
AVAILABLE_ON_EVENT = (
    "SELECT (SELECT count(*) FROM seats WHERE event_id = :id AND status = 'available') - "
    "(SELECT count(*) FROM seat_holds h JOIN seats hs ON hs.id = h.seat_id "
    " AND hs.status = 'available' WHERE h.event_id = :id AND h.expires_at > now())"
)
HELD_BY_ANOTHER = "One or more seats are held by another buyer"

BAD_BODY: dict[int | str, dict[str, Any]] = {
    400: {"model": Problem, "description": "Body is not valid JSON"}
}

EventId = Annotated[int, Path(ge=1, le=MAX_ID)]
OrderId = Annotated[int, Path(ge=1, le=MAX_JSON_INT)]


@dataclass(frozen=True)
class AuthUser:
    id: int
    is_admin: bool
    is_support: bool = False


P = ParamSpec("P")
R = TypeVar("R")


def releases_connection(endpoint: Callable[P, R]) -> Callable[P, R]:
    """Close the request's session the moment the endpoint returns.

    FastAPI runs sync endpoints and the cleanup of sync dependencies as
    separate jobs on a shared 40-thread pool. If the session were only closed
    in the dependency's cleanup, a finished request would keep its database
    connection while queueing for a thread to run that cleanup. Under a spike
    every thread ends up waiting for a connection and every connection is held
    by a request waiting for a thread: the pool deadlocks until it times out.
    The spike test found this (see docs/findings.md). Rule: never
    hold a connection while waiting for a thread.
    """

    @functools.wraps(endpoint)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return endpoint(*args, **kwargs)
        finally:
            session = kwargs.get("session")
            if isinstance(session, Session):
                session.close()

    return wrapper


@dataclass(frozen=True)
class Paging:
    limit: int | None
    offset: int


def make_paging_dependency(enforce_limit: bool) -> Callable[..., Paging]:
    if enforce_limit:

        def paging(
            limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = DEFAULT_PAGE,
            offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
        ) -> Paging:
            return Paging(limit, offset)

    else:
        # Problem: no_page_limit. Any limit is accepted and leaving it out
        # returns every row.
        def paging(  # type: ignore[misc]
            limit: Annotated[int | None, Query(ge=1)] = None,
            offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
        ) -> Paging:
            return Paging(limit, offset)

    return paging


def create_app(
    settings: Settings | None = None, span_exporter: SpanExporter | None = None
) -> FastAPI:
    """The API. `span_exporter` turns tracing on with that exporter (tests)."""
    settings = settings or Settings.from_env()
    engine: Engine = make_engine(
        settings.database_url,
        settings.db_pool_size,
        settings.db_max_overflow,
        statement_timeout_ms=settings.db_statement_timeout_ms,
        lock_timeout_ms=settings.db_lock_timeout_ms,
        connect_timeout_s=settings.db_connect_timeout_s,
    )
    make_session: sessionmaker = make_sessionmaker(engine)
    flags = feature_flags.Flags(engine, settings.flags_refresh_seconds)
    passwords = auth.Passwords.make(
        settings.password_hash_memory_kib, settings.password_hash_time_cost
    )
    # Wrong passwords per account (by email, known or not) and address, per
    # account from all addresses, and sign-ups per address.
    login_failures = RateLimiter(
        settings.login_failures_per_window, window_seconds=settings.login_failure_window_seconds
    )
    account_failures = RateLimiter(settings.account_failures_per_hour, window_seconds=3600)
    signups = RateLimiter(settings.signups_per_hour, window_seconds=3600)
    tracer_provider = tracing.make_provider(settings.otlp_endpoint, span_exporter)
    tracer = tracer_provider.get_tracer("booking-api") if tracer_provider else None
    if tracer is not None:
        tracing.trace_queries(engine, tracer)
    limiter = RateLimiter(settings.rate_limit_per_minute)
    # Failed authentications, counted per client address (pentest BP-03).
    auth_failures = RateLimiter(settings.auth_failures_per_minute)
    promo_failures = RateLimiter(
        settings.promo_failures_per_window, window_seconds=settings.promo_failure_window_seconds
    )
    stats_cache: TTLCache[EventStats] = TTLCache(
        settings.stats_ttl_seconds, single_flight=not settings.has("cache_stampede")
    )
    # Problem: memory_leak. The buffer was meant to hold "the last few" seat maps
    # for debugging, but as a plain list it keeps every one ever served.
    debug_buffer: list[Any] | deque[Any] = (
        [] if settings.has("memory_leak") else deque(maxlen=settings.debug_buffer_size)
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        init_db(engine, with_seat_index=not settings.has("missing_index"))
        feature_flags.create_table(engine)
        flags.start()
        sender = (
            mail.Sender(
                engine, settings.smtp_host, settings.smtp_port, settings.mail_interval_seconds
            )
            if settings.smtp_host
            else None
        )
        if sender is not None:
            sender.start()
        yield
        if sender is not None:
            sender.stop()
        flags.stop()
        if tracer_provider is not None:
            tracer_provider.shutdown()  # sends any spans still batched
        engine.dispose()

    app = FastAPI(
        title="Booking API",
        version="1.0.0",
        description="Event booking API used as a performance and API testing lab.",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.stats_cache = stats_cache
    app.state.debug_buffer = debug_buffer
    app.state.limiter = limiter
    app.state.auth_failures = auth_failures

    async def database_unavailable(request: Request, exc: Exception) -> JSONResponse:
        DB_UNAVAILABLE.inc()
        detail = "The booking service is temporarily unavailable. Please try again shortly."
        if request.method == "POST" and request.url.path == "/orders":
            # The failure may have come after the order was saved: say so.
            detail += " If you were placing an order, check your orders before trying again."
        return JSONResponse(
            {"detail": detail},
            status_code=503,
            headers={"Retry-After": str(DB_RETRY_AFTER_SECONDS)},
        )

    # Handlers are looked up by exception class, so each one is registered.
    for error in DATABASE_UNAVAILABLE_ERRORS:
        app.add_exception_handler(error, database_unavailable)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        headers = dict(exc.headers or {})
        if exc.status_code == 405:
            # Starlette only lists the methods of the first route that matched
            # the path. List every method this path supports.
            allowed: set[str] = set()
            for route in app.router.routes:
                if isinstance(route, APIRoute):
                    match, _ = route.matches(request.scope)
                    if match in (Match.FULL, Match.PARTIAL):
                        allowed |= route.methods or set()
            headers["Allow"] = ", ".join(sorted(allowed))
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=headers)

    @app.middleware("http")
    async def measure(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        counter = QueryCounter()
        token = current_counter.set(counter)
        started = time.perf_counter()
        span = None
        span_scope = None
        if tracer is not None:
            span_scope = tracer.start_as_current_span(
                request.method,
                context=tracing.incoming(request.headers),
                kind=SpanKind.SERVER,
                attributes={"http.request.method": request.method},
            )
            span = span_scope.__enter__()
        try:
            response = await call_next(request)
        except BaseException as error:
            if span_scope is not None:
                span_scope.__exit__(type(error), error, error.__traceback__)
            raise
        finally:
            current_counter.reset(token)
        elapsed = time.perf_counter() - started
        route = getattr(request.scope.get("route"), "path", "unmatched")
        if span is not None and span_scope is not None:
            # Named by route template, so /orders/7 and /orders/8 group together.
            span.update_name(f"{request.method} {route}")
            span.set_attribute("http.route", route)
            span.set_attribute("http.response.status_code", response.status_code)
            span.set_attribute("db.query_count", counter.count)
            if response.status_code >= 500:
                span.set_status(Status(StatusCode.ERROR))
            response.headers["X-Trace-Id"] = format(span.get_span_context().trace_id, "032x")
            span_scope.__exit__(None, None, None)
        if route != "/metrics":
            HTTP_REQUESTS.labels(request.method, route, str(response.status_code)).inc()
            HTTP_LATENCY.labels(request.method, route).observe(elapsed)
            DB_QUERIES.labels(route).observe(counter.count)
        response.headers["X-DB-Queries"] = str(counter.count)
        if (
            "x-api-key" in request.headers
            or "authorization" in request.headers
            or request.url.path.startswith("/auth/")
        ):
            # A response to an authenticated request is that buyer's data: never
            # let a browser or a shared proxy keep a copy (pentest BP-08).
            response.headers["Cache-Control"] = "no-store"
        return response

    def get_session() -> Iterator[Session]:
        session = make_session()
        try:
            yield session
        finally:
            session.close()  # rolls back anything not committed

    api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
    # A session token from POST /auth/login, as "Authorization: Bearer <token>".
    bearer_scheme = HTTPBearer(auto_error=False)
    BearerDep = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)]

    def _session_user(session: Session, token: str) -> AuthUser | None:
        """The user of a live session: not signed out, not expired. One query."""
        row = session.execute(
            select(User.id, User.is_admin, User.is_support)
            .join(AuthSession, AuthSession.user_id == User.id)
            .where(
                AuthSession.token_hash == auth.token_hash(token),
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > func.now(),
            )
        ).first()
        return None if row is None else AuthUser(row.id, row.is_admin, row.is_support)

    def current_user(
        request: Request,
        key: Annotated[str | None, Depends(api_key_header)],
        bearer: BearerDep,
    ) -> AuthUser:
        """A signed-in buyer (session token) or a test tool (API key)."""
        if not key and bearer is None:
            raise HTTPException(401, "Sign in, or send an X-API-Key header")
        # A client that keeps presenting wrong keys is refused before the lookup,
        # so it can't keep guessing at full speed (pentest BP-03). Checked first:
        # answering 401 vs 200 after the limit would still confirm a guess.
        client = request.client.host if request.client else "unknown"
        blocked = auth_failures.peek(client)
        if blocked is not None:
            AUTH_THROTTLED.inc()
            raise HTTPException(
                429,
                "Too many failed sign-ins; try again later",
                headers={"Retry-After": RateLimiter.retry_after_header(blocked)},
            )
        # A short session of its own, closed before this function returns, so
        # no connection is held while the request waits for its next thread.
        with make_session() as session:
            if bearer is not None:
                user = _session_user(session, bearer.credentials)
            else:
                found = session.scalar(select(User).where(User.api_key_hash == hash_key(key or "")))
                user = (
                    None if found is None else AuthUser(found.id, found.is_admin, found.is_support)
                )
        if user is None:
            auth_failures.check(client)
            if bearer is not None:
                raise HTTPException(401, "Your session has ended. Please sign in again.")
            raise HTTPException(401, "Unknown API key")
        wait = limiter.check(key if bearer is None and key else f"user:{user.id}")
        if wait is not None:
            RATE_LIMITED.inc()
            raise HTTPException(
                429,
                "Rate limit exceeded",
                headers={"Retry-After": RateLimiter.retry_after_header(wait)},
            )
        return user

    def optional_user(
        request: Request,
        key: Annotated[str | None, Depends(api_key_header)],
        bearer: BearerDep,
    ) -> AuthUser | None:
        """The buyer if signed in or a key was sent (a wrong one is still 401), else None."""
        return current_user(request, key, bearer) if key or bearer is not None else None

    def _require_flag(name: str, user: AuthUser) -> None:
        if not flags.is_on(name, user.id):
            raise HTTPException(403, f"{feature_flags.FLAGS[name]} isn't available to you yet")

    def admin_user(user: Annotated[AuthUser, Depends(current_user)]) -> AuthUser:
        if not user.is_admin:
            raise HTTPException(403, "Admin only")
        return user

    def _hold_window(session: Session, user: AuthUser, event_id: int) -> datetime | None:
        """The latest a hold of this buyer's on this event may last (pentest BP-09).

        The window starts at their first hold and lasts hold_max_seconds,
        however often they renew; then they can't hold seats for this event
        until the cooling-off time has passed too, when a new window starts.
        The buyer's row is already locked (by the buyer cap), so two of their
        requests can't both start a window. None when the limit is off.
        """
        if not settings.hold_max_seconds:
            return None
        started, now = session.execute(
            text(
                "INSERT INTO hold_windows (user_id, event_id, started_at) "
                "VALUES (:user, :event, now()) "
                "ON CONFLICT (user_id, event_id) DO UPDATE SET started_at = CASE "
                "  WHEN hold_windows.started_at + make_interval(secs => :max + :cool) <= now() "
                "  THEN now() ELSE hold_windows.started_at END "
                "RETURNING started_at, now()"
            ),
            {
                "user": user.id,
                "event": event_id,
                "max": settings.hold_max_seconds,
                "cool": settings.hold_cooldown_seconds,
            },
        ).one()
        ends = started + timedelta(seconds=settings.hold_max_seconds)
        if now >= ends:
            HOLD_LIMIT_HIT.inc()
            again = ends + timedelta(seconds=settings.hold_cooldown_seconds)
            wait = (again - now).total_seconds()
            minutes = settings.hold_max_seconds // 60
            raise HTTPException(
                409,
                f"You've held seats for this event for {minutes} minutes. Buy them now, "
                f"or hold seats again in {max(1, math.ceil(wait / 60))} minutes.",
                headers={"Retry-After": RateLimiter.retry_after_header(wait)},
            )
        return ends

    def _promo_allowed(user: AuthUser, code: str | None) -> None:
        """Refuse every promo code for a while once a buyer has had too many
        refused (pentest BP-10). Checked before the code is looked up, so a
        correct guess after the limit isn't confirmed."""
        if code is None:
            return
        blocked = promo_failures.peek(str(user.id))
        if blocked is not None:
            PROMO_GUESSES_BLOCKED.inc()
            raise HTTPException(
                429,
                "Too many promo codes tried. Please wait before trying another.",
                headers={"Retry-After": RateLimiter.retry_after_header(blocked)},
            )

    def _find_promo(session: Session, user: AuthUser, code: str | None, *, lock: bool) -> Any:
        _promo_allowed(user, code)
        try:
            return shop.find_promo(session, code, lock=lock)
        except HTTPException as refused:
            # Unknown, expired or used up: each one counts toward the limit.
            if refused.status_code == 409:
                promo_failures.check(str(user.id))
            raise

    def support_user(user: Annotated[AuthUser, Depends(current_user)]) -> AuthUser:
        # Admins can use the console too; buyers can't. Support staff get
        # nothing beyond it: every /admin route still answers them 403.
        if not (user.is_support or user.is_admin):
            raise HTTPException(403, "Support only")
        return user

    paging_dep = make_paging_dependency(enforce_limit=not settings.has("no_page_limit"))
    SessionDep = Annotated[Session, Depends(get_session)]
    PagingDep = Annotated[Paging, Depends(paging_dep)]
    UserDep = Annotated[AuthUser, Depends(current_user)]

    # ------------------------------------------------------------- endpoints

    @app.get("/health", response_model=HealthOut, tags=["ops"])
    def health() -> HealthOut:
        return HealthOut(status="ok", bugs=sorted(settings.bugs))

    @app.get("/ready", include_in_schema=False)
    def ready() -> dict[str, str]:
        """Readiness: can this instance serve requests? (resilience-lab RL-03)

        /health is liveness and stays 200 while the process runs. This checks
        the database too, so a load balancer can stop sending traffic while
        it's unreachable; the error handler above turns a failure into 503.
        """
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ready"}

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        DEBUG_BUFFER_ENTRIES.set(len(debug_buffer))
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.get("/events", response_model=EventPage, tags=["events"])
    @releases_connection
    def list_events(session: SessionDep, page: PagingDep) -> EventPage:
        total = session.scalar(text("SELECT count(*) FROM events")) or 0

        if settings.has("n_plus_one"):
            # Problem: n_plus_one. One query for the page, then one more per event.
            rows = session.execute(
                select(Event).order_by(Event.id).limit(page.limit).offset(page.offset)
            ).scalars()
            items = []
            for event in rows:
                available = session.scalar(text(AVAILABLE_ON_EVENT), {"id": event.id})
                items.append(_event_out(event, available or 0))
        else:
            # Fix: count seats for the whole page in the same query.
            result = session.execute(
                text(
                    "SELECT e.id, e.name, e.venue, e.starts_at, "
                    "       count(s.id) - (SELECT count(*) FROM seat_holds h "
                    "         JOIN seats hs ON hs.id = h.seat_id AND hs.status = 'available' "
                    "         WHERE h.event_id = e.id AND h.expires_at > now()) AS available "
                    "FROM (SELECT * FROM events ORDER BY id LIMIT :limit OFFSET :offset) e "
                    "LEFT JOIN seats s ON s.event_id = e.id AND s.status = 'available' "
                    "GROUP BY e.id, e.name, e.venue, e.starts_at ORDER BY e.id"
                ),
                {"limit": page.limit, "offset": page.offset},
            )
            items = [
                EventOut(
                    id=r.id,
                    name=r.name,
                    venue=r.venue,
                    starts_at=r.starts_at,
                    available_seats=r.available,
                )
                for r in result
            ]
        return EventPage(items=items, total=total, limit=page.limit, offset=page.offset)

    @app.get("/events/{event_id}", response_model=EventOut, responses=NOT_FOUND, tags=["events"])
    @releases_connection
    def get_event(event_id: EventId, session: SessionDep) -> EventOut:
        event = _require_event(session, event_id)
        available = session.scalar(text(AVAILABLE_ON_EVENT), {"id": event_id})
        return _event_out(event, available or 0)

    @app.get(
        "/events/{event_id}/seats",
        response_model=SeatPage,
        responses=NOT_FOUND,
        tags=["events"],
    )
    @releases_connection
    def list_seats(
        event_id: EventId,
        session: SessionDep,
        page: PagingDep,
        status: Annotated[str, Query(pattern="^(available|held|sold)$")] = "available",
    ) -> SeatPage:
        _require_event(session, event_id)
        held = (
            select(SeatHold.seat_id)
            .where(SeatHold.seat_id == Seat.id, SeatHold.expires_at > func.now())
            .exists()
        )
        wanted = {
            "available": (Seat.status == "available") & ~held,
            "held": (Seat.status == "available") & held,
            "sold": Seat.status == "sold",
        }[status]
        seats = session.execute(
            select(Seat)
            .where(Seat.event_id == event_id, wanted)
            .order_by(Seat.id)
            .limit(page.limit)
            .offset(page.offset)
        ).scalars()
        items = [
            SeatOut(
                id=s.id,
                label=s.label,
                price_cents=s.price_cents,
                status=status,
                section=s.section,
                row=s.row,
                number=s.number,
            )
            for s in seats
        ]
        debug_buffer.append({"event_id": event_id, "seats": [i.model_dump() for i in items]})
        return SeatPage(items=items, limit=page.limit, offset=page.offset)

    @app.get(
        "/events/{event_id}/stats",
        response_model=EventStats,
        responses=NOT_FOUND,
        tags=["events"],
    )
    @releases_connection
    def event_stats(event_id: EventId, session: SessionDep) -> EventStats:
        # The cache is checked before touching the database, so a cache hit
        # never takes a pooled connection. (Checking the event first meant
        # every request waiting on a recompute held a connection, and a crowd
        # of 100 emptied the pool.) A 404 raised inside compute isn't cached.

        def compute() -> EventStats:
            _require_event(session, event_id)
            STATS_RECOMPUTES.inc()
            if settings.stats_delay_ms:
                session.execute(text("SELECT pg_sleep(:s)"), {"s": settings.stats_delay_ms / 1000})
            row = session.execute(
                text(
                    "SELECT count(*) AS total, "
                    "       count(*) FILTER (WHERE status = 'sold') AS sold, "
                    "       coalesce(sum(price_cents) FILTER (WHERE status = 'sold'), 0) "
                    "         AS revenue "
                    "FROM seats WHERE event_id = :id"
                ),
                {"id": event_id},
            ).one()
            return EventStats(
                event_id=event_id,
                seats_total=row.total,
                seats_sold=row.sold,
                revenue_cents=row.revenue,
            )

        return stats_cache.get_or_compute(event_id, compute)

    @app.post(
        "/orders",
        status_code=201,
        response_model=OrderOut,
        responses={
            **AUTH_RESPONSES,
            **BAD_BODY,
            403: {"model": Problem, "description": "The shop or promo codes are off for you"},
            404: {"model": Problem, "description": "A seat or product does not exist"},
            409: {
                "model": Problem,
                "description": "A seat is taken, a product is out of stock, a limit is hit, "
                "or the promo code can't be used",
            },
        },
        tags=["orders"],
    )
    @releases_connection
    def create_order(body: OrderIn, user: UserDep, session: SessionDep) -> OrderOut:
        """Buy seats, products or both, with an optional promo code.

        Rows are locked in one order everywhere (seats, the buyer, products,
        then the promo code), so orders and holds can't deadlock.
        """
        seat_ids = sorted(set(body.seat_ids))
        if len(seat_ids) != len(body.seat_ids):
            raise HTTPException(409, "The same seat is listed twice")
        _check_flags(body, user)

        seats: list[Seat] = []
        # When each event starts, for the order's cancellation deadline. It
        # comes with the seats (a join, not a query of its own).
        starts: dict[int, datetime] = {}
        with_start = select(Seat, Event.starts_at).join(Event, Event.id == Seat.event_id)
        if seat_ids and settings.has("race"):
            # Problem: race. Read without locking, check, do slow work, then
            # write unconditionally. Two buyers can both pass the check.
            rows = session.execute(with_start.where(Seat.id.in_(seat_ids))).all()
            seats = [seat for seat, _ in rows]
            starts = {seat.event_id: start for seat, start in rows}
            _check_seats(seats, seat_ids)
            _check_holds(session, user, seat_ids)
            _check_buyer_cap(session, user, seats, settings.max_seats_per_buyer_per_event)
        elif seat_ids:
            # Fix: lock the rows (in id order, so overlapping orders can't
            # deadlock) before checking them. A second buyer waits here and then
            # sees the seat as sold.
            # Only the seats are locked (OF seats), not their event.
            rows = session.execute(
                with_start.where(Seat.id.in_(seat_ids)).order_by(Seat.id).with_for_update(of=Seat)
            ).all()
            seats = [seat for seat, _ in rows]
            starts = {seat.event_id: start for seat, start in rows}
            _check_seats(seats, seat_ids)
            # After the lock, in its own statement: see _check_holds.
            _check_holds(session, user, seat_ids)
            _check_buyer_cap(session, user, seats, settings.max_seats_per_buyer_per_event)

        # The shop costs no queries for an order of seats alone.
        # Problem oversell / promo_race: read without locking (the switches
        # exist to prove the race tests catch it).
        lines = shop.load_products(session, body.products, lock=not settings.has("oversell"))
        shop.check_add_ons(session, user.id, lines, {seat.event_id for seat in seats})
        promo = _find_promo(session, user, body.promo_code, lock=not settings.has("promo_race"))
        priced = shop.price(sum(seat.price_cents for seat in seats), lines, promo)

        _charge_payment(settings)
        if seat_ids and settings.has("race"):
            session.execute(update(Seat).where(Seat.id.in_(seat_ids)).values(status="sold"))
        else:
            for seat in seats:
                seat.status = "sold"
        for line in lines:
            if line.product.stock is not None:
                line.product.stock -= line.quantity
        if promo is not None:
            promo.uses += 1
            PROMO_USES.inc()

        order = Order(
            user_id=user.id,
            total_cents=priced.total_cents,
            discount_cents=priced.discount_cents,
            promo_code=promo.code if promo else None,
            reference=new_reference(),
        )
        session.add(order)
        session.flush()
        session.add_all(
            OrderItem(order_id=order.id, seat_id=s.id, price_cents=s.price_cents) for s in seats
        )
        session.add_all(
            OrderProduct(
                order_id=order.id,
                product_id=line.product.id,
                quantity=line.quantity,
                price_cents=line.product.price_cents,
            )
            for line in lines
        )
        # Add-ons for an event the buyer has seats at from an earlier order: the
        # one case that needs its own query for a start time.
        missing = {
            line.product.event_id for line in lines if line.product.event_id is not None
        } - starts.keys()
        if missing:
            for event_id, start in session.execute(
                select(Event.id, Event.starts_at).where(Event.id.in_(missing))
            ):
                starts[event_id] = start
        if settings.has("receipt_in_request") and settings.smtp_host:
            # Problem: receipt_in_request. Email the receipt before the order
            # commits: a mail server that's down or slow now fails or stalls
            # the order, and a receipt goes out even if the commit then fails.
            _send_receipt_now(settings, session, order, seats, lines)
            order.receipt_sent_at = datetime.now(UTC)
        session.commit()
        ORDERS_CREATED.inc()
        return _order_out(
            order,
            OrderParts(
                items=[
                    OrderItemOut(seat_id=s.id, label=s.label, price_cents=s.price_cents)
                    for s in seats
                ],
                products=[
                    OrderProductOut(
                        product_id=line.product.id,
                        name=line.product.name,
                        quantity=line.quantity,
                        price_cents=line.product.price_cents,
                    )
                    for line in lines
                ],
                starts=list(starts.values()),
            ),
        )

    @app.post(
        "/quote",
        response_model=Quote,
        responses={
            **AUTH_RESPONSES,
            **BAD_BODY,
            403: {"model": Problem, "description": "The shop or promo codes are off for you"},
            404: {"model": Problem, "description": "A seat or product does not exist"},
            409: {
                "model": Problem,
                "description": "A limit is hit or the promo code can't be used",
            },
        },
        tags=["orders"],
    )
    @releases_connection
    def quote(body: OrderIn, user: UserDep, session: SessionDep) -> Quote:
        """What this order would cost, with the promo code applied, without placing it.

        Checks products, stock and the promo code the way an order does. Seats
        only have to exist: whether they're still free is settled when you buy.
        """
        _check_flags(body, user)
        seat_ids = sorted(set(body.seat_ids))
        seats = list(session.scalars(select(Seat).where(Seat.id.in_(seat_ids)))) if seat_ids else []
        if len(seats) != len(body.seat_ids):
            raise HTTPException(404, "One or more seats do not exist")
        lines = shop.load_products(session, body.products, lock=False)
        shop.check_add_ons(session, user.id, lines, {seat.event_id for seat in seats})
        promo = _find_promo(session, user, body.promo_code, lock=False)
        priced = shop.price(sum(seat.price_cents for seat in seats), lines, promo)
        return Quote(
            seats_cents=priced.seats_cents,
            products_cents=priced.products_cents,
            subtotal_cents=priced.subtotal_cents,
            discount_cents=priced.discount_cents,
            total_cents=priced.total_cents,
            promo_code=promo.code if promo else None,
        )

    @app.get(
        "/events/{event_id}/products",
        response_model=list[ProductOut],
        responses=NOT_FOUND,
        tags=["shop"],
    )
    @releases_connection
    def event_products(event_id: EventId, session: SessionDep) -> list[ProductOut]:
        """Add-ons for an event, such as parking and drinks. They need a seat at the event."""
        _require_event(session, event_id)
        return [
            _product_out(p)
            for p in session.scalars(
                select(Product).where(Product.event_id == event_id).order_by(Product.id)
            )
        ]

    def _check_flags(body: OrderIn, user: AuthUser) -> None:
        # Checked in memory, before any query: refused orders cost nothing.
        if settings.has("unenforced_flag"):
            # Problem: unenforced_flag. The flags are reported to the website,
            # which hides what's off, but the API doesn't check them.
            return
        if body.products:
            _require_flag("shop", user)
        if body.promo_code:
            _require_flag("promo_codes", user)

    # ------------------------------------------------------------ signing in

    SIGNED_OUT: dict[int | str, dict[str, Any]] = {
        401: {"model": Problem, "description": "Not signed in, or the session ended"}
    }
    TOO_MANY: dict[int | str, dict[str, Any]] = {
        429: {"model": Problem, "description": "Too many attempts; see Retry-After"}
    }

    def _too_many(wait: float, detail: str) -> HTTPException:
        AUTH_THROTTLED.inc()
        return HTTPException(
            429, detail, headers={"Retry-After": RateLimiter.retry_after_header(wait)}
        )

    def _client(request: Request) -> str:
        return request.client.host if request.client else "unknown"

    def _start_session(session: Session, user: User) -> SessionOut:
        # Ended sessions are kept until the user next signs in, then deleted, so
        # a copied token keeps getting a clear 401 meanwhile and the table holds
        # about one row per live session, not one per sign-in ever.
        session.execute(
            delete(AuthSession).where(
                AuthSession.user_id == user.id,
                or_(AuthSession.revoked_at.is_not(None), AuthSession.expires_at <= func.now()),
            )
        )
        token, digest = auth.new_token()
        expires = datetime.now(UTC) + timedelta(hours=settings.session_hours)
        session.add(AuthSession(user_id=user.id, token_hash=digest, expires_at=expires))
        return SessionOut(token=token, expires_at=expires, user=_account(user))

    def _account(user: User) -> AccountOut:
        return AccountOut(id=user.id, name=user.name, email=user.email, is_support=user.is_support)

    def _guessing_limits(email: str, client: str) -> tuple[tuple[RateLimiter, str], ...]:
        """The limits a wrong password counts against.

        Per account and address, not per account alone: an account-only lock
        let anyone lock the owner out with a few wrong guesses (pentest BP-12).
        The per-account ceiling across addresses still stops guessing spread
        over many addresses, and the per-address limit stops one address
        trying one password on many accounts.
        """
        return (
            (auth_failures, client),
            (login_failures, f"{email}|{client}"),
            (account_failures, email),
        )

    def _refuse_if_guessing(email: str, client: str) -> None:
        for limiter_, key in _guessing_limits(email, client):
            blocked = limiter_.peek(key)
            if blocked is not None:
                raise _too_many(blocked, "Too many failed sign-ins; try again later")

    def _count_wrong_password(email: str, client: str) -> None:
        for limiter_, key in _guessing_limits(email, client):
            limiter_.check(key)

    def _require_session(bearer: HTTPAuthorizationCredentials | None) -> str:
        if bearer is None:
            raise HTTPException(401, "Sign in first: this needs a session, not an API key")
        return bearer.credentials

    @app.post(
        "/auth/register",
        status_code=201,
        response_model=SessionOut,
        responses={
            **BAD_BODY,
            409: {"model": Problem, "description": "An account with that email already exists"},
            **TOO_MANY,
        },
        tags=["auth"],
    )
    @releases_connection
    def register(body: RegisterIn, request: Request, session: SessionDep) -> SessionOut:
        """Create an account and sign in. Passwords: 12 to 128 characters, not a
        common one, and not the email address."""
        client = _client(request)
        wait = signups.peek(client)
        if wait is not None:
            raise _too_many(wait, "Too many new accounts from here; try again later")
        email = auth.normalize_email(body.email)
        problem = auth.password_problem(body.password, email)
        if problem is not None:
            # A password the rules refuse doesn't use up a sign-up: someone
            # trying a few short passwords shouldn't be locked out for an hour.
            raise HTTPException(400, problem)
        # Every sign-up that reaches the email check counts, taken or not, since
        # "taken" is what the limit stops being looked up in bulk (BP-13).
        wait = signups.check(client)
        if wait is not None:
            raise _too_many(wait, "Too many new accounts from here; try again later")
        if session.scalar(select(User.id).where(func.lower(User.email) == email)) is not None:
            # Says the email is taken: sign-up can't avoid it, unlike sign-in.
            # The sign-up limit per address keeps it from being a fast lookup.
            raise HTTPException(409, "An account with that email already exists. Sign in instead.")
        user = User(
            name=body.name.strip(),
            email=email,
            password_hash=passwords.hash(body.password),
            is_admin=False,
            is_support=False,
        )
        session.add(user)
        try:
            session.flush()
        except sa_exc.IntegrityError:
            session.rollback()  # the same email, registered a moment ago
            raise HTTPException(
                409, "An account with that email already exists. Sign in instead."
            ) from None
        out = _start_session(session, user)
        session.commit()
        return out

    @app.post(
        "/auth/login",
        response_model=SessionOut,
        responses={
            **BAD_BODY,
            401: {"model": Problem, "description": "Email or password is incorrect"},
            **TOO_MANY,
        },
        tags=["auth"],
    )
    @releases_connection
    def login(body: LoginIn, request: Request, session: SessionDep) -> SessionOut:
        """Sign in with an email and password. Returns a session token.

        A wrong email and a wrong password get the same answer. Wrong
        passwords are limited per account and address (5, then one every 3
        minutes), per account from all addresses (100 an hour), and per
        address across accounts (30 a minute); past a limit, 429.
        """
        client = _client(request)
        email = auth.normalize_email(body.email)
        # Checked before the password, so a right guess past the limit isn't confirmed.
        _refuse_if_guessing(email, client)
        user = session.scalar(select(User).where(func.lower(User.email) == email))
        if settings.has("login_enumeration"):
            # Problem: login_enumeration. Different words for "no such account"
            # and "wrong password", and no hash check for an unknown email (so
            # it answers faster): either way, anyone can test who has an account.
            if user is None or user.password_hash is None:
                raise HTTPException(401, "No account with that email")
            if not passwords.verify(user.password_hash, body.password):
                _count_wrong_password(email, client)
                raise HTTPException(401, "Wrong password")
        elif not passwords.verify(user.password_hash if user else None, body.password):
            _count_wrong_password(email, client)
            LOGIN_FAILURES.inc()
            raise HTTPException(401, auth.LOGIN_FAILED)
        assert user is not None and user.password_hash is not None
        if passwords.needs_rehash(user.password_hash):
            user.password_hash = passwords.hash(body.password)  # upgrade to today's cost
        out = _start_session(session, user)
        session.commit()
        return out

    @app.post("/auth/logout", status_code=204, responses=SIGNED_OUT, tags=["auth"])
    @releases_connection
    def logout(bearer: BearerDep, session: SessionDep) -> Response:
        """End this session. The token stops working at once."""
        token = _require_session(bearer)
        found = session.scalars(
            select(AuthSession).where(AuthSession.token_hash == auth.token_hash(token))
        ).one_or_none()
        if found is None:
            # A token this server never issued. Signing out twice is fine (204);
            # a made-up token is not a session at all.
            raise HTTPException(401, "Your session has ended. Please sign in again.")
        if found.revoked_at is None and not settings.has("session_survives_logout"):
            found.revoked_at = func.now()
            session.commit()
        # Problem: session_survives_logout. The app forgets the token, but the
        # server doesn't: a copy (a shared computer, a leaked log) still works.
        return Response(status_code=204)

    @app.get("/auth/me", response_model=AccountOut, responses=AUTH_RESPONSES, tags=["auth"])
    @releases_connection
    def me(user: UserDep, session: SessionDep) -> AccountOut:
        """Who is signed in."""
        found = session.get(User, user.id)
        assert found is not None
        return _account(found)

    @app.post(
        "/auth/password",
        status_code=204,
        responses={
            **BAD_BODY,
            **SIGNED_OUT,
            403: {"model": Problem, "description": "The current password is wrong"},
            **TOO_MANY,
        },
        tags=["auth"],
    )
    @releases_connection
    def change_password(
        body: PasswordChangeIn, bearer: BearerDep, request: Request, session: SessionDep
    ) -> Response:
        """Change your password. Every other session ends; this one stays signed in."""
        token = _require_session(bearer)
        user_auth = current_user(request, None, bearer)
        user = session.get(User, user_auth.id)
        assert user is not None
        email = auth.normalize_email(user.email or "")
        client = _client(request)
        _refuse_if_guessing(email, client)
        if not passwords.verify(user.password_hash, body.current_password):
            _count_wrong_password(email, client)
            raise HTTPException(403, "Your current password is wrong")
        problem = auth.password_problem(body.new_password, email)
        if problem is not None:
            raise HTTPException(400, problem)
        user.password_hash = passwords.hash(body.new_password)
        session.execute(
            update(AuthSession)
            .where(
                AuthSession.user_id == user.id,
                AuthSession.token_hash != auth.token_hash(token),
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=func.now())
        )
        session.commit()
        return Response(status_code=204)

    @app.get(
        "/flags",
        responses={401: {"model": Problem, "description": "Unknown API key"}},
        tags=["flags"],
    )
    def my_flags(
        user: Annotated[AuthUser | None, Depends(optional_user)],
    ) -> dict[str, bool]:
        """Which features are on for you (or, without a key, for any visitor).

        Send your key to get your own answer: a feature being rolled out to
        some buyers is on for you only if you're one of them.
        """
        user_id = user.id if user else None
        return {flag.name: flags.is_on(flag.name, user_id) for flag in flags.all()}

    @app.get(
        "/admin/flags",
        response_model=list[FlagOut],
        responses={**AUTH_RESPONSES, 403: {"model": Problem, "description": "Not an admin"}},
        tags=["admin"],
    )
    def list_flags(_admin: Annotated[AuthUser, Depends(admin_user)]) -> list[FlagOut]:
        return [_flag_out(flag) for flag in flags.all()]

    @app.put(
        "/admin/flags/{name}",
        response_model=FlagOut,
        responses={
            **AUTH_RESPONSES,
            **BAD_BODY,
            403: {"model": Problem, "description": "Not an admin"},
            404: {"model": Problem, "description": "No such flag"},
        },
        tags=["admin"],
    )
    def set_flag(
        name: Annotated[str, Path(max_length=40)],
        body: FlagIn,
        admin: Annotated[AuthUser, Depends(admin_user)],
    ) -> FlagOut:
        """Turn a feature on or off, or roll it out to a share of buyers.

        Raising the percent only adds buyers: everyone who had it keeps it.
        Each change is recorded in the audit log (GET /admin/support-audit).
        """
        if name not in feature_flags.FLAGS:
            raise HTTPException(404, "No such flag")
        return _flag_out(flags.set(name, body.enabled, body.rollout_percent, admin.id))

    def _flag_out(flag: feature_flags.Flag) -> FlagOut:
        return FlagOut(
            name=flag.name,
            description=feature_flags.FLAGS[flag.name],
            enabled=flag.enabled,
            rollout_percent=flag.rollout_percent,
        )

    @app.get("/products", response_model=list[ProductOut], tags=["shop"])
    @releases_connection
    def merch(session: SessionDep) -> list[ProductOut]:
        """Merch, sold on its own or with seats."""
        return [
            _product_out(p)
            for p in session.scalars(
                select(Product).where(Product.event_id.is_(None)).order_by(Product.id)
            )
        ]

    @app.post(
        "/admin/products",
        status_code=201,
        response_model=ProductOut,
        responses={
            **AUTH_RESPONSES,
            **BAD_BODY,
            403: {"model": Problem, "description": "Not an admin"},
            404: {"model": Problem, "description": "The event does not exist"},
        },
        tags=["admin"],
    )
    @releases_connection
    def create_product(
        body: ProductIn,
        _admin: Annotated[AuthUser, Depends(admin_user)],
        session: SessionDep,
    ) -> ProductOut:
        if body.event_id is not None:
            _require_event(session, body.event_id)
        product = Product(**body.model_dump())
        session.add(product)
        session.commit()
        return _product_out(product)

    @app.post(
        "/admin/promo-codes",
        status_code=201,
        responses={
            **AUTH_RESPONSES,
            **BAD_BODY,
            403: {"model": Problem, "description": "Not an admin"},
            409: {"model": Problem, "description": "The code already exists"},
        },
        tags=["admin"],
    )
    @releases_connection
    def create_promo(
        body: PromoIn,
        _admin: Annotated[AuthUser, Depends(admin_user)],
        session: SessionDep,
    ) -> dict[str, str]:
        if session.get(PromoCode, body.code) is not None:
            raise HTTPException(409, "That code already exists")
        session.add(PromoCode(**body.model_dump()))
        session.commit()
        return {"code": body.code}

    @app.put(
        "/events/{event_id}/hold",
        response_model=HoldOut,
        responses={
            **AUTH_RESPONSES,
            **BAD_BODY,
            404: {"model": Problem, "description": "The event or a seat does not exist"},
            409: {
                "model": Problem,
                "description": "A seat is sold or held by someone else, or over the buyer limit",
            },
        },
        tags=["holds"],
    )
    @releases_connection
    def hold_seats(event_id: EventId, body: HoldIn, user: UserDep, session: SessionDep) -> HoldOut:
        """Hold these seats for a while, so no one else can buy them.

        Replaces any seats you already hold for this event, and restarts the
        timer. Buy them with POST /orders before the hold expires.
        """
        _require_event(session, event_id)
        seat_ids = sorted(set(body.seat_ids))
        if len(seat_ids) != len(body.seat_ids):
            raise HTTPException(409, "The same seat is listed twice")
        if settings.has("hold_race"):
            # Problem: hold_race. Read the holds in the same statement that locks
            # the seats, saving a query. Under READ COMMITTED the statement that
            # waited for the lock still sees the holds from before it waited.
            rows = session.execute(
                select(Seat, SeatHold.user_id, SeatHold.expires_at)
                .outerjoin(SeatHold, SeatHold.seat_id == Seat.id)
                .where(Seat.id.in_(seat_ids), Seat.event_id == event_id)
                .order_by(Seat.id)
                .with_for_update(of=Seat)
            ).all()
            seats = [row[0] for row in rows]
            _check_seats(seats, seat_ids)
            now = datetime.now(UTC)
            if any(u not in (None, user.id) and e > now for _, u, e in rows):
                raise HTTPException(409, HELD_BY_ANOTHER)
        else:
            # Fix: lock the seats (in id order, like orders, so holds and
            # orders can't deadlock), then check holds in a statement of its own.
            seats = list(
                session.execute(
                    select(Seat)
                    .where(Seat.id.in_(seat_ids), Seat.event_id == event_id)
                    .order_by(Seat.id)
                    .with_for_update()
                ).scalars()
            )
            _check_seats(seats, seat_ids)
            _check_holds(session, user, seat_ids)
        _check_buyer_cap(session, user, seats, settings.max_seats_per_buyer_per_event)
        hold_until = _hold_window(session, user, event_id)
        # Any hold rows left on these seats are expired or ours.
        session.execute(
            delete(SeatHold).where(
                (SeatHold.user_id == user.id) & (SeatHold.event_id == event_id)
                | SeatHold.seat_id.in_(seat_ids)
            )
        )
        expires_at = session.scalars(
            text(
                "INSERT INTO seat_holds (seat_id, event_id, user_id, expires_at) "
                "SELECT unnest(CAST(:ids AS bigint[])), :event, :user, "
                "       LEAST(now() + make_interval(secs => :secs), "
                "             COALESCE(CAST(:until AS timestamptz), 'infinity')) "
                "RETURNING expires_at"
            ),
            {
                "ids": seat_ids,
                "event": event_id,
                "user": user.id,
                "secs": settings.hold_seconds,
                "until": hold_until,
            },
        ).first()
        session.commit()
        HOLDS_PLACED.inc()
        assert expires_at is not None
        return HoldOut(event_id=event_id, seat_ids=seat_ids, expires_at=expires_at)

    @app.get(
        "/events/{event_id}/hold",
        response_model=HoldOut,
        responses={**AUTH_RESPONSES, 404: {"model": Problem, "description": "No seats held"}},
        tags=["holds"],
    )
    @releases_connection
    def get_hold(event_id: EventId, user: UserDep, session: SessionDep) -> HoldOut:
        """The seats you hold for this event, and when the hold ends."""
        _require_event(session, event_id)
        rows = session.execute(
            select(SeatHold.seat_id, SeatHold.expires_at)
            .join(Seat, Seat.id == SeatHold.seat_id)
            .where(
                SeatHold.user_id == user.id,
                SeatHold.event_id == event_id,
                SeatHold.expires_at > func.now(),
                Seat.status == "available",
            )
            .order_by(SeatHold.seat_id)
        ).all()
        if not rows:
            raise HTTPException(404, "You don't hold any seats for this event")
        return HoldOut(
            event_id=event_id,
            seat_ids=[r.seat_id for r in rows],
            expires_at=min(r.expires_at for r in rows),
        )

    @app.delete(
        "/events/{event_id}/hold",
        status_code=204,
        responses={**AUTH_RESPONSES, **NOT_FOUND},
        tags=["holds"],
    )
    @releases_connection
    def release_hold(event_id: EventId, user: UserDep, session: SessionDep) -> Response:
        """Let go of the seats you hold for this event. Safe to repeat."""
        _require_event(session, event_id)
        session.execute(
            delete(SeatHold).where(SeatHold.user_id == user.id, SeatHold.event_id == event_id)
        )
        session.commit()
        return Response(status_code=204)

    @app.get("/orders", response_model=OrderPage, responses=AUTH_RESPONSES, tags=["orders"])
    @releases_connection
    def list_orders(
        user: UserDep,
        session: SessionDep,
        limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = DEFAULT_PAGE,
        offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    ) -> OrderPage:
        orders = list(
            session.execute(
                select(Order)
                .where(Order.user_id == user.id)
                .order_by(Order.id.desc())
                .limit(limit)
                .offset(offset)
            ).scalars()
        )
        parts = _load_order_parts(session, [o.id for o in orders])
        return OrderPage(
            items=[_order_out(o, parts[o.id]) for o in orders], limit=limit, offset=offset
        )

    @app.get(
        "/orders/{order_id}",
        response_model=OrderOut,
        responses={**AUTH_RESPONSES, **NOT_FOUND},
        tags=["orders"],
    )
    @releases_connection
    def get_order(order_id: OrderId, user: UserDep, session: SessionDep) -> OrderOut:
        # Scoped to the caller, so someone else's order id is a plain 404
        # (OWASP API1, broken object level authorization).
        order = session.scalar(select(Order).where(Order.id == order_id, Order.user_id == user.id))
        if order is None:
            raise HTTPException(404, "Order not found")
        return _order_out(order, _load_order_parts(session, [order.id])[order.id])

    def cancel(session: Session, order: Order, *, enforce_deadline: bool) -> OrderParts:
        """Cancel a paid order and refund it in full; the caller commits.

        The order row must already be locked (unless double_refund is on).
        Rows are then locked in the same order as placing an order (seats,
        products, the promo code), so cancelling and buying can't deadlock.
        Stock and promo uses change with one UPDATE each (stock = stock + n),
        never read-then-write.
        """
        if order.cancelled_at is not None:
            raise HTTPException(409, "This order is already cancelled")
        parts = _load_order_parts(session, [order.id])[order.id]
        deadline = parts.cancel_by
        if enforce_deadline and deadline is not None and datetime.now(UTC) >= deadline:
            raise HTTPException(
                409, "Cancellations close 24 hours before the event. Contact support for help."
            )
        _check_no_orphan_add_ons(session, order, parts)
        _refund_payment(settings)

        seat_ids = sorted(item.seat_id for item in parts.items)
        if seat_ids:
            session.execute(
                select(Seat.id).where(Seat.id.in_(seat_ids)).order_by(Seat.id).with_for_update()
            )
            session.execute(update(Seat).where(Seat.id.in_(seat_ids)).values(status="available"))
        returned: dict[int, int] = {}
        for line in parts.products:
            returned[line.product_id] = returned.get(line.product_id, 0) + line.quantity
        if returned:
            # Like the seats: lock in id order (the order buying locks them in,
            # so the two can't deadlock), then one UPDATE for every product.
            # Two queries however many products: one UPDATE each grew with the
            # order (found writing the load test's query budgets).
            product_ids = sorted(returned)
            session.execute(
                select(Product.id)
                .where(Product.id.in_(product_ids))
                .order_by(Product.id)
                .with_for_update()
            )
            session.execute(
                update(Product)
                .where(Product.id.in_(product_ids), Product.stock.is_not(None))
                .values(stock=Product.stock + case(returned, value=Product.id))
            )
        if order.promo_code is not None:
            session.execute(
                update(PromoCode)
                .where(PromoCode.code == order.promo_code, PromoCode.uses > 0)
                .values(uses=PromoCode.uses - 1)
            )
        order.cancelled_at = datetime.now(UTC)
        order.refund_cents = order.total_cents
        REFUNDS.inc()
        return parts

    def lock_order(session: Session, *conditions: Any) -> Order | None:
        query = select(Order).where(*conditions)
        if not settings.has("double_refund"):
            # Fix: lock the order first. A second cancel waits here, then sees
            # it cancelled. Problem double_refund: both read it as paid.
            query = query.with_for_update()
        return session.scalar(query)

    @app.post(
        "/orders/{order_id}/cancel",
        response_model=OrderOut,
        responses={
            **AUTH_RESPONSES,
            **NOT_FOUND,
            409: {"model": Problem, "description": "Already cancelled, or too late to cancel"},
        },
        tags=["orders"],
    )
    @releases_connection
    def cancel_order(order_id: OrderId, user: UserDep, session: SessionDep) -> OrderOut:
        """Cancel your order for a full refund, up to 24 hours before its earliest event.

        Its seats go back on sale, its products back in stock, and its promo
        code use is given back. An order of merch only has no deadline.
        """
        order = lock_order(session, Order.id == order_id, Order.user_id == user.id)
        if order is None:
            raise HTTPException(404, "Order not found")
        parts = cancel(session, order, enforce_deadline=True)
        session.commit()
        return _order_out(order, parts)

    # ------------------------------------------------------------ support console

    SupportDep = Annotated[AuthUser, Depends(support_user)]
    SUPPORT_RESPONSES: dict[int | str, dict[str, Any]] = {
        **AUTH_RESPONSES,
        **NOT_FOUND,
        403: {"model": Problem, "description": "Not support staff"},
    }

    def audit(
        session: Session,
        actor: AuthUser,
        action: str,
        target: str,
        found: bool,
        *,
        note: str | None = None,
        commit: bool = True,
    ) -> None:
        """Record a lookup and commit it before the caller returns anything.

        Committed here, so a miss (404) is kept too. If the row can't be
        written, the request fails and no buyer data goes out.
        """
        if settings.has("unaudited_lookup"):
            return
        session.add(
            SupportAudit(actor_id=actor.id, action=action, target=target, found=found, note=note)
        )
        if commit:
            session.commit()

    @app.get(
        "/support/orders/{reference}",
        response_model=SupportOrderOut,
        responses=SUPPORT_RESPONSES,
        tags=["support"],
    )
    @releases_connection
    def support_find_order(
        reference: Annotated[str, Path(min_length=1, max_length=40)],
        staff: SupportDep,
        session: SessionDep,
    ) -> SupportOrderOut:
        """Find any buyer's order by the reference they quote. Every lookup is audited."""
        wanted = normalize(reference)
        found = (
            None
            if wanted is None
            else session.execute(
                select(Order, User.name)
                .join(User, User.id == Order.user_id)
                .where(Order.reference == wanted)
            ).first()
        )
        audit(session, staff, "order_lookup", wanted or safe_target(reference), found is not None)
        if found is None:
            raise HTTPException(404, "No order with that reference")
        order, buyer_name = found
        out = _order_out(order, _load_order_parts(session, [order.id])[order.id])
        return SupportOrderOut(
            **out.model_dump(), buyer=SupportBuyer(id=order.user_id, name=buyer_name)
        )

    @app.post(
        "/support/orders/{reference}/cancel",
        response_model=SupportOrderOut,
        responses={
            **SUPPORT_RESPONSES,
            **BAD_BODY,
            409: {"model": Problem, "description": "Already cancelled, or it has add-ons"},
        },
        tags=["support"],
    )
    @releases_connection
    def support_cancel_order(
        reference: Annotated[str, Path(min_length=1, max_length=40)],
        body: SupportCancelIn,
        staff: SupportDep,
        session: SessionDep,
    ) -> SupportOrderOut:
        """Cancel a buyer's order for them, with a reason.

        Support may cancel after the 24-hour deadline, as a goodwill
        exception; the reason and the outcome go in the audit log either way.
        """
        wanted = normalize(reference)
        target = wanted or safe_target(reference)
        reason = body.reason.strip()
        order = None if wanted is None else lock_order(session, Order.reference == wanted)
        try:
            if order is None:
                raise HTTPException(404, "No order with that reference")
            parts = cancel(session, order, enforce_deadline=False)
        except HTTPException as refused:
            session.rollback()
            audit(
                session,
                staff,
                "order_cancel",
                target,
                order is not None,
                note=f"{reason} (refused: {refused.detail})"[:200],
            )
            raise
        # The cancellation and its audit row commit together.
        audit(session, staff, "order_cancel", target, True, note=reason, commit=False)
        session.commit()
        buyer_name = session.scalar(select(User.name).where(User.id == order.user_id)) or ""
        return SupportOrderOut(
            **_order_out(order, parts).model_dump(),
            buyer=SupportBuyer(id=order.user_id, name=buyer_name),
        )

    @app.get(
        "/support/buyers/{buyer_id}",
        response_model=SupportBuyerOut,
        responses=SUPPORT_RESPONSES,
        tags=["support"],
    )
    @releases_connection
    def support_find_buyer(
        buyer_id: Annotated[int, Path(ge=1, le=MAX_ID)],
        staff: SupportDep,
        session: SessionDep,
    ) -> SupportBuyerOut:
        """A buyer's recent orders and current holds. Every lookup is audited.

        Staff accounts (admins, support) answer 404: the console is for
        helping buyers, not for looking up colleagues.
        """
        buyer = session.scalar(
            select(User).where(
                User.id == buyer_id, User.is_admin.is_(False), User.is_support.is_(False)
            )
        )
        audit(session, staff, "buyer_lookup", str(buyer_id), buyer is not None)
        if buyer is None:
            raise HTTPException(404, "No buyer with that id")
        seat_count = (
            select(func.count())
            .select_from(OrderItem)
            .where(OrderItem.order_id == Order.id)
            .scalar_subquery()
        )
        product_count = (
            select(func.coalesce(func.sum(OrderProduct.quantity), 0))
            .where(OrderProduct.order_id == Order.id)
            .scalar_subquery()
        )
        orders = session.execute(
            select(Order, seat_count, product_count)
            .where(Order.user_id == buyer.id)
            .order_by(Order.id.desc())
            .limit(20)
        ).all()
        order_count = session.scalar(
            select(func.count()).select_from(Order).where(Order.user_id == buyer.id)
        )
        holds = session.execute(
            select(SeatHold, Event.name, Seat.label)
            .join(Seat, Seat.id == SeatHold.seat_id)
            .join(Event, Event.id == SeatHold.event_id)
            .where(SeatHold.user_id == buyer.id, SeatHold.expires_at > func.now())
            .order_by(SeatHold.event_id, Seat.id)
        ).all()
        return SupportBuyerOut(
            id=buyer.id,
            name=buyer.name,
            order_count=order_count or 0,
            orders=[
                SupportOrderSummary(
                    id=o.id,
                    reference=o.reference,
                    total_cents=o.total_cents,
                    created_at=o.created_at,
                    seat_count=seats,
                    product_count=products,
                    promo_code=o.promo_code,
                    status="cancelled" if o.cancelled_at else "paid",
                )
                for o, seats, products in orders
            ],
            holds=[
                SupportHoldOut(
                    event_id=h.event_id,
                    event_name=event_name,
                    seat_id=h.seat_id,
                    label=label,
                    expires_at=h.expires_at,
                )
                for h, event_name, label in holds
            ],
        )

    @app.get(
        "/admin/support-audit",
        response_model=AuditPage,
        responses={**AUTH_RESPONSES, 403: {"model": Problem, "description": "Not an admin"}},
        tags=["admin"],
    )
    @releases_connection
    def support_audit_log(
        _admin: Annotated[AuthUser, Depends(admin_user)],
        session: SessionDep,
        actor_id: Annotated[int | None, Query(ge=1, le=MAX_ID)] = None,
        limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = DEFAULT_PAGE,
        offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    ) -> AuditPage:
        """Every support lookup, newest first. Admins only: support can't read
        (or tidy up) the record of their own lookups."""
        query = select(SupportAudit, User.name).join(User, User.id == SupportAudit.actor_id)
        if actor_id is not None:
            query = query.where(SupportAudit.actor_id == actor_id)
        rows = session.execute(
            query.order_by(SupportAudit.id.desc()).limit(limit).offset(offset)
        ).all()
        return AuditPage(
            items=[
                AuditEntryOut(
                    id=a.id,
                    actor_id=a.actor_id,
                    actor_name=name,
                    action=a.action,
                    target=a.target,
                    found=a.found,
                    note=a.note,
                    created_at=a.created_at,
                )
                for a, name in rows
            ],
            limit=limit,
            offset=offset,
        )

    @app.post(
        "/admin/events",
        status_code=201,
        response_model=EventCreated,
        responses={
            **AUTH_RESPONSES,
            **BAD_BODY,
            403: {"model": Problem, "description": "Not an admin"},
        },
        tags=["admin"],
    )
    @releases_connection
    def create_event(
        body: EventIn,
        _admin: Annotated[AuthUser, Depends(admin_user)],
        session: SessionDep,
    ) -> EventCreated:
        event = Event(name=body.name, venue=body.venue, starts_at=body.starts_at)
        session.add(event)
        session.flush()
        layout = _layout(body)
        # One statement for every seat, however many sections: arrays unnested
        # side by side, so creating an event costs the same queries as before.
        # ORDER BY the array position, so seat ids follow seating order.
        session.execute(
            text(
                "INSERT INTO seats "
                "(event_id, label, price_cents, status, section, seat_row, seat_number) "
                "SELECT :event, l, p, 'available', s, r, n "
                "FROM unnest(CAST(:labels AS text[]), CAST(:prices AS int[]), "
                "CAST(:sections AS text[]), CAST(:rows AS text[]), CAST(:numbers AS int[])) "
                "WITH ORDINALITY AS t(l, p, s, r, n, i) ORDER BY i"
            ),
            {
                "event": event.id,
                "labels": [f"{row}-{n}" for _, row, n, _ in layout],
                "prices": [price for *_, price in layout],
                "sections": [section for section, *_ in layout],
                "rows": [row for _, row, _, _ in layout],
                "numbers": [n for _, _, n, _ in layout],
            },
        )
        session.commit()
        return EventCreated(id=event.id, seats=len(layout))

    # GET /flags takes an optional key: FastAPI documents every security
    # dependency as required, so say "no key, or the key" here ({} is none).
    generate_openapi = app.openapi

    def openapi_with_optional_key() -> dict[str, Any]:
        schema = generate_openapi()
        # FastAPI lists the two ways to sign in as one requirement (both); they
        # are alternatives (either), which OpenAPI writes as separate entries.
        both: dict[str, list[str]] = {"APIKeyHeader": [], "HTTPBearer": []}
        for operations in schema["paths"].values():
            for operation in operations.values():
                if isinstance(operation, dict) and operation.get("security") == [both]:
                    operation["security"] = [{"APIKeyHeader": []}, {"HTTPBearer": []}]
        schema["paths"]["/flags"]["get"]["security"] = [
            {},
            {"APIKeyHeader": []},
            {"HTTPBearer": []},
        ]
        return schema

    app.openapi = openapi_with_optional_key  # type: ignore[method-assign]

    return app


# ------------------------------------------------------------------ helpers


def _layout(body: EventIn) -> list[tuple[str, str, int, int]]:
    """Every seat of a new event as (section, row, number, price), in seating order.

    Simple events are one row "S" in section "General" (labels S-1, S-2, ...).
    Layouts take row letters in order across sections, front to back.
    """
    if isinstance(body, SimpleEventIn):
        return [("General", "S", n, body.price_cents) for n in range(1, body.seats + 1)]
    seats = []
    letters = iter(ROW_LETTERS)
    for section in body.sections:
        for _ in range(section.rows):
            row = next(letters)
            seats += [
                (section.name, row, n, section.price_cents)
                for n in range(1, section.seats_per_row + 1)
            ]
    return seats


def _event_out(event: Event, available: int) -> EventOut:
    return EventOut(
        id=event.id,
        name=event.name,
        venue=event.venue,
        starts_at=event.starts_at,
        available_seats=available,
    )


def _require_event(session: Session, event_id: int) -> Event:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(404, "Event not found")
    return event


def _check_seats(seats: list[Seat], wanted: list[int]) -> None:
    if len(seats) != len(wanted):
        raise HTTPException(404, "One or more seats do not exist")
    if any(seat.status != "available" for seat in seats):
        ORDER_CONFLICTS.inc()
        raise HTTPException(409, "One or more seats are already taken")


def _product_out(product: Product) -> ProductOut:
    return ProductOut(
        id=product.id,
        event_id=product.event_id,
        name=product.name,
        description=product.description,
        category=product.category,
        price_cents=product.price_cents,
        stock_left=product.stock,
        max_per_order=product.max_per_order,
    )


@dataclass
class OrderParts:
    """What's in an order, and when its events start (for the cancel deadline)."""

    items: list[OrderItemOut] = field(default_factory=list)
    products: list[OrderProductOut] = field(default_factory=list)
    starts: list[datetime] = field(default_factory=list)

    @property
    def cancel_by(self) -> datetime | None:
        return min(self.starts) - CANCEL_WINDOW if self.starts else None


def _order_out(order: Order, parts: OrderParts) -> OrderOut:
    return OrderOut(
        id=order.id,
        reference=order.reference,
        total_cents=order.total_cents,
        created_at=order.created_at,
        items=parts.items,
        products=parts.products,
        discount_cents=order.discount_cents,
        promo_code=order.promo_code,
        status="cancelled" if order.cancelled_at else "paid",
        cancel_by=parts.cancel_by,
        cancelled_at=order.cancelled_at,
        refund_cents=order.refund_cents,
    )


def _load_order_parts(session: Session, order_ids: list[int]) -> dict[int, OrderParts]:
    """Every order's seats and products, with their events' start times.

    Two queries however many orders and items (no query per item), each
    joined to the events for the start times.
    """
    parts = {order_id: OrderParts() for order_id in order_ids}
    if not order_ids:
        return parts
    for item, label, starts_at in session.execute(
        select(OrderItem, Seat.label, Event.starts_at)
        .join(Seat, Seat.id == OrderItem.seat_id)
        .join(Event, Event.id == Seat.event_id)
        .where(OrderItem.order_id.in_(order_ids))
        .order_by(OrderItem.id)
    ):
        part = parts[item.order_id]
        part.items.append(
            OrderItemOut(seat_id=item.seat_id, label=label, price_cents=item.price_cents)
        )
        part.starts.append(starts_at)
    for line, name, starts_at in session.execute(
        select(OrderProduct, Product.name, Event.starts_at)
        .join(Product, Product.id == OrderProduct.product_id)
        .outerjoin(Event, Event.id == Product.event_id)
        .where(OrderProduct.order_id.in_(order_ids))
        .order_by(OrderProduct.id)
    ):
        part = parts[line.order_id]
        part.products.append(
            OrderProductOut(
                product_id=line.product_id,
                name=name,
                quantity=line.quantity,
                price_cents=line.price_cents,
            )
        )
        if starts_at is not None:
            part.starts.append(starts_at)
    return parts


def _check_no_orphan_add_ons(session: Session, order: Order, parts: OrderParts) -> None:
    """Cancelling someone's only seats at an event would leave their parking or
    drinks for it, bought in another order, with no ticket. Refuse, and say
    which order to cancel first."""
    if not parts.items:
        return

    def active_others(o: Any) -> Any:
        return (o.user_id == order.user_id) & o.cancelled_at.is_(None) & (o.id != order.id)

    other_orders = active_others(Order)
    # Its own alias, so it isn't tied to the outer query's order.
    seat_order = aliased(Order)
    seat_elsewhere = (
        select(OrderItem.id)
        .join(seat_order, seat_order.id == OrderItem.order_id)
        .join(Seat, Seat.id == OrderItem.seat_id)
        .where(active_others(seat_order), Seat.event_id == Product.event_id)
        .exists()
    )
    events_here = (
        select(Seat.event_id)
        .join(OrderItem, OrderItem.seat_id == Seat.id)
        .where(OrderItem.order_id == order.id)
    )
    blocking = session.execute(
        select(Order.reference, Event.name)
        .join(OrderProduct, OrderProduct.order_id == Order.id)
        .join(Product, Product.id == OrderProduct.product_id)
        .join(Event, Event.id == Product.event_id)
        .where(other_orders, Product.event_id.in_(events_here), ~seat_elsewhere)
        .limit(1)
    ).first()
    if blocking is not None:
        reference, event_name = blocking
        raise HTTPException(
            409,
            f"Order {reference} has add-ons for {event_name}, which need a seat. "
            "Cancel that order first.",
        )


def _send_receipt_now(
    settings: Settings, session: Session, order: Order, seats: list[Seat], lines: list[Any]
) -> None:
    """The receipt_in_request problem: send synchronously, inside the order."""
    to = session.scalar(select(User.email).where(User.id == order.user_id))
    if not to:
        return
    message = mail.receipt(
        to,
        order.reference,
        [mail.Line(f"Seat {s.label}", s.price_cents) for s in seats]
        + [
            mail.Line(
                f"{line.product.name} x {line.quantity}", line.product.price_cents * line.quantity
            )
            for line in lines
        ],
        order.discount_cents,
        order.promo_code,
        order.total_cents,
        None,
    )
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=5) as smtp:
        smtp.send_message(message)


def _refund_payment(settings: Settings) -> None:
    """Stand-in for a refund through the payment provider."""
    if settings.payment_delay_ms:
        time.sleep(settings.payment_delay_ms / 1000)


def _check_holds(session: Session, user: AuthUser, seat_ids: list[int]) -> None:
    """Refuse seats someone else holds. Call after locking the seats.

    This must be its own statement, not a join in the locking query: under
    READ COMMITTED, a query that waits for a row lock re-checks only the locked
    rows, so a hold another buyer committed while we waited would be missed
    and both buyers could get the seat.
    """
    taken = session.scalar(
        select(func.count())
        .select_from(SeatHold)
        .where(
            SeatHold.seat_id.in_(seat_ids),
            SeatHold.user_id != user.id,
            SeatHold.expires_at > func.now(),
        )
    )
    if taken:
        HOLD_CONFLICTS.inc()
        raise HTTPException(409, HELD_BY_ANOTHER)


def _check_buyer_cap(session: Session, user: AuthUser, seats: list[Seat], cap: int) -> None:
    """One buyer may hold at most `cap` seats per event, across orders (pentest BP-02).

    The buyer's row is locked first, so two of their orders running at once
    can't both pass the count. Seats are already locked, always before the
    buyer, so the lock order is the same for every order and can't deadlock.
    """
    if not cap:
        return
    session.execute(select(User.id).where(User.id == user.id).with_for_update())
    wanted = Tally(seat.event_id for seat in seats)
    rows = session.execute(
        select(Seat.event_id, func.count())
        .join(OrderItem, OrderItem.seat_id == Seat.id)
        .join(Order, Order.id == OrderItem.order_id)
        .where(
            Order.user_id == user.id,
            Order.cancelled_at.is_(None),
            Seat.event_id.in_(list(wanted)),
        )
        .group_by(Seat.event_id)
    )
    held = {event: count for event, count in rows}
    if any(held.get(event, 0) + count > cap for event, count in wanted.items()):
        BUYER_CAP_HIT.inc()
        raise HTTPException(409, f"You can hold at most {cap} seats for one event")


def _charge_payment(settings: Settings) -> None:
    """Stand-in for a call to a payment provider."""
    if settings.payment_delay_ms:
        time.sleep(settings.payment_delay_ms / 1000)


app = create_app()
