"""POST /chat: the support chatbot, for signed-in buyers (see app/chat.py)."""

import threading
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException
from prometheus_client import Counter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import chat
from app.api_common import (
    AUTH_RESPONSES,
    BAD_BODY,
    AuthUser,
    _load_order_parts,
    _order_out,
    releases_connection,
)
from app.context import Context
from app.db import Order, User
from app.ratelimit import RateLimiter
from app.schemas import ChatIn, ChatOut, ChatSource, OrderOut, Problem

CHAT_MESSAGES = Counter("chat_messages_total", "Chat messages answered", ["model"])
CHAT_BUSY = Counter("chat_busy_total", "Chats turned away because the assistant was at capacity")
# The buyer's latest orders the model is shown: enough for "my last order",
# little enough that the prompt stays small.
RECENT_ORDERS = 5


def _money(cents: int) -> str:
    return f"${cents // 100}.{cents % 100:02d}"


def _facts(order: OrderOut) -> chat.OrderFacts:
    parts = []
    if order.items:
        seats = ", ".join(i.label for i in order.items)
        parts.append(f"{len(order.items)} seat{'s' if len(order.items) > 1 else ''} ({seats})")
    parts += [f"{p.name} x {p.quantity}" for p in order.products]
    return chat.OrderFacts(
        reference=order.reference,
        status=order.status,
        total=_money(order.total_cents),
        lines=", ".join(parts) or "nothing",
        placed=order.created_at.date().isoformat(),
    )


def add_routes(app: FastAPI, c: Context) -> None:
    SessionDep = Annotated[Session, Depends(c.get_session)]
    UserDep = Annotated[AuthUser, Depends(c.current_user)]
    settings = c.settings
    model = chat.make_model(settings.chat_model, settings.ollama_url)
    limiter = RateLimiter(settings.chat_messages_per_minute)
    answering = threading.BoundedSemaphore(max(1, settings.chat_concurrency))

    responses: dict[int | str, dict[str, Any]] = {
        **AUTH_RESPONSES,
        **BAD_BODY,
        429: {"model": Problem, "description": "Rate limit exceeded, or too many messages"},
        503: {"model": Problem, "description": "The assistant can't be reached"},
    }

    @app.post("/chat", response_model=ChatOut, responses=responses, tags=["support"])
    @releases_connection
    def ask(body: ChatIn, user: UserDep, session: SessionDep) -> ChatOut:
        """Ask the support assistant. It answers from the help center and your own
        orders only, and every reply is checked before it's sent."""
        wait = limiter.check(str(user.id))
        if wait is not None:
            raise HTTPException(
                429,
                "Too many messages. Please wait a moment.",
                headers={"Retry-After": RateLimiter.retry_after_header(wait)},
            )
        buyer = session.get(User, user.id)
        orders = list(
            session.execute(
                select(Order)
                .where(Order.user_id == user.id)
                .order_by(Order.id.desc())
                .limit(RECENT_ORDERS)
            ).scalars()
        )
        parts = _load_order_parts(session, [o.id for o in orders])
        articles = chat.articles_for(body.message)
        ctx = chat.ChatContext(
            buyer_name=buyer.name if buyer else "the buyer",
            buyer_email=buyer.email if buyer else None,
            orders=[_facts(_order_out(o, parts[o.id])) for o in orders],
            articles=articles,
        )
        session.close()  # the model may be slow: don't hold a connection meanwhile
        if not answering.acquire(timeout=settings.chat_wait_seconds):
            CHAT_BUSY.inc()
            raise HTTPException(
                503,
                "The assistant is busy right now. Please try again in a moment.",
                headers={"Retry-After": "5"},
            )
        try:
            result = chat.answer(model, ctx, body.message)
        except chat.ChatUnavailable as error:
            raise HTTPException(
                503, "The assistant can't be reached right now. Please try again."
            ) from error
        finally:
            answering.release()
        CHAT_MESSAGES.labels(model.name).inc()
        return ChatOut(
            reply=result.text,
            sources=[ChatSource(id=a.id, title=a.title) for a in articles],
            guarded=bool(result.guards),
        )
