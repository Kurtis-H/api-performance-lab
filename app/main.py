"""Booking API: events, seats and orders, with switchable performance problems.

create_app builds what the routes share (settings, the database, limits,
dependencies) and adds each area's routes from app/routes/. Search app/ for
``settings.has(`` to see each problem next to its fix.
"""

import time
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from opentelemetry.sdk.trace.export import SpanExporter
from opentelemetry.trace import SpanKind, Status, StatusCode
from sqlalchemy import Engine, case, func, select, update
from sqlalchemy.orm import Session, sessionmaker
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.routing import Match

from app import auth, mail, tracing, webhooks
from app import flags as feature_flags
from app import waitlist as waitlist_core
from app.api_common import (
    AUTH_THROTTLED,
    DATABASE_UNAVAILABLE_ERRORS,
    DB_QUERIES,
    DB_RETRY_AFTER_SECONDS,
    DB_UNAVAILABLE,
    HTTP_LATENCY,
    HTTP_REQUESTS,
    RATE_LIMITED,
    REFUNDS,
    AuthUser,
    OrderParts,
    _check_no_orphan_add_ons,
    _load_order_parts,
    _refund_payment,
    make_paging_dependency,
)
from app.cache import TTLCache
from app.config import Settings
from app.context import Context
from app.db import (
    AuthSession,
    Order,
    Product,
    PromoCode,
    QueryCounter,
    Seat,
    User,
    current_counter,
    init_db,
    make_engine,
    make_sessionmaker,
)
from app.keys import hash_key
from app.ratelimit import RateLimiter
from app.routes import auth as auth_routes
from app.routes import catalog, chat, events, holds, ops, orders, support, waitlist
from app.routes import flags as flag_routes
from app.routes import webhooks as webhook_routes
from app.schemas import (
    EventStats,
)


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
    card_failures = RateLimiter(
        settings.card_failures_per_window, window_seconds=settings.card_failure_window_seconds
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
        init_db(
            engine,
            with_seat_index=not settings.has("missing_index"),
            every_start=settings.has("migrations_every_start"),
        )
        feature_flags.create_table(engine)
        flags.start()
        sender = (
            mail.Sender(
                engine,
                settings.smtp_host,
                settings.smtp_port,
                settings.mail_interval_seconds,
                confirm_url=settings.signup_confirm_url,
                link_hours=settings.signup_link_hours,
            )
            if settings.smtp_host
            else None
        )
        if sender is not None:
            sender.start()
        dispatcher = webhooks.Dispatcher(
            engine,
            interval=settings.webhook_interval_seconds,
            allow_private=settings.webhook_allow_private,
        )
        dispatcher.start()
        yield
        dispatcher.stop()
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

    @app.exception_handler(RequestValidationError)
    async def invalid_body(request: Request, exc: RequestValidationError) -> JSONResponse:
        """FastAPI's 422, without the values that were sent.

        By default each error repeats the value that failed ("input"), which
        would send a mistyped card number or password straight back, and into
        any log or proxy that records responses. Where and why is enough.
        """
        errors = [
            {key: value for key, value in error.items() if key not in ("input", "url")}
            for error in exc.errors()
        ]
        return JSONResponse({"detail": jsonable_encoder(errors)}, status_code=422)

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
        # Found by the ZAP scan (DAST): a browser shouldn't guess a response's
        # type from its bytes, and no other site should be able to load these
        # responses as an image or script (the apps read them with fetch, which
        # CORS governs instead).
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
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

    def _flag_on(name: str, user: AuthUser) -> bool:
        return flags.is_on(name, user.id)

    def _require_flag(name: str, user: AuthUser) -> None:
        if not flags.is_on(name, user.id):
            raise HTTPException(403, f"{feature_flags.FLAGS[name]} isn't available to you yet")

    def admin_user(user: Annotated[AuthUser, Depends(current_user)]) -> AuthUser:
        if not user.is_admin:
            raise HTTPException(403, "Admin only")
        return user

    def support_user(user: Annotated[AuthUser, Depends(current_user)]) -> AuthUser:
        # Admins can use the console too; buyers can't. Support staff get
        # nothing beyond it: every /admin route still answers them 403.
        if not (user.is_support or user.is_admin):
            raise HTTPException(403, "Support only")
        return user

    paging_dep = make_paging_dependency(enforce_limit=not settings.has("no_page_limit"))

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
            # Seats back on sale go to the waitlist first, in this transaction,
            # before anyone browsing can take them.
            for event_id in waitlist_core.lines_for_seats(session, seat_ids):
                waitlist_core.advance(session, event_id, settings.waitlist_offer_seconds)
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
        # Partners hear about it in this transaction's outbox (app/webhooks.py).
        webhooks.enqueue(
            session,
            "order.cancelled",
            webhooks.order_data(order, len(parts.items), len(parts.products))
            | {"refund_cents": order.refund_cents},
        )
        return parts

    def lock_order(session: Session, *conditions: Any) -> Order | None:
        query = select(Order).where(*conditions)
        if not settings.has("double_refund"):
            # Fix: lock the order first. A second cancel waits here, then sees
            # it cancelled. Problem double_refund: both read it as paid.
            query = query.with_for_update()
        return session.scalar(query)

    # The routes, one module per area (app/routes/), sharing this context.
    context = Context(
        account_failures=account_failures,
        admin_user=admin_user,
        auth_failures=auth_failures,
        bearer_scheme=bearer_scheme,
        cancel=cancel,
        current_user=current_user,
        debug_buffer=debug_buffer,
        engine=engine,
        flags=flags,
        get_session=get_session,
        lock_order=lock_order,
        login_failures=login_failures,
        optional_user=optional_user,
        paging_dep=paging_dep,
        passwords=passwords,
        promo_failures=promo_failures,
        card_failures=card_failures,
        require_flag=_require_flag,
        flag_on=_flag_on,
        settings=settings,
        signups=signups,
        stats_cache=stats_cache,
        support_user=support_user,
    )
    ops.add_routes(app, context)
    events.add_routes(app, context)
    orders.add_routes(app, context)
    auth_routes.add_routes(app, context)
    flag_routes.add_routes(app, context)
    catalog.add_routes(app, context)
    holds.add_routes(app, context)
    webhook_routes.add_routes(app, context)
    waitlist.add_routes(app, context)
    support.add_routes(app, context)
    chat.add_routes(app, context)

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


app = create_app()
