"""Partner webhooks: admins register endpoints, and order events are signed and sent."""

from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from fastapi.exceptions import RequestValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import webhooks
from app.api_common import (
    AUTH_RESPONSES,
    BAD_BODY,
    NOT_FOUND,
    AuthUser,
    WebhookId,
    releases_connection,
)
from app.context import Context
from app.db import Webhook, WebhookDelivery
from app.schemas import (
    Problem,
    WebhookCreated,
    WebhookDeliveryOut,
    WebhookIn,
    WebhookOut,
)

MAX_WEBHOOKS = 20


def _out(hook: Webhook) -> WebhookOut:
    return WebhookOut(
        id=hook.id, url=hook.url, events=hook.events, active=hook.active, created_at=hook.created_at
    )


def add_routes(app: FastAPI, c: Context) -> None:
    SessionDep = Annotated[Session, Depends(c.get_session)]
    AdminDep = Annotated[AuthUser, Depends(c.admin_user)]
    allow_private = c.settings.webhook_allow_private

    @app.post(
        "/admin/webhooks",
        status_code=201,
        response_model=WebhookCreated,
        responses={
            **AUTH_RESPONSES,
            **BAD_BODY,
            409: {"model": Problem, "description": "Too many webhooks"},
        },
        tags=["webhooks"],
    )
    @releases_connection
    def create_webhook(body: WebhookIn, _admin: AdminDep, session: SessionDep) -> WebhookCreated:
        """Send order events to a partner's URL. The signing secret is shown only in this answer."""
        try:
            webhooks.check_url(body.url, allow_private=allow_private)
        except webhooks.UnsafeUrl as refused:
            # The same shape as any other bad field, so clients handle one kind of 422.
            raise RequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "url"),
                        "msg": str(refused),
                        "input": body.url,
                    }
                ]
            ) from refused
        active = session.query(Webhook).filter(Webhook.active).count()
        if active >= MAX_WEBHOOKS:
            raise HTTPException(409, f"At most {MAX_WEBHOOKS} webhooks; delete one first")
        hook = Webhook(
            url=body.url,
            secret=webhooks.new_secret(),
            events=sorted(set(body.events)),
            active=True,
        )
        session.add(hook)
        session.commit()
        return WebhookCreated(**_out(hook).model_dump(), secret=hook.secret)

    @app.get(
        "/admin/webhooks",
        response_model=list[WebhookOut],
        responses=AUTH_RESPONSES,
        tags=["webhooks"],
    )
    @releases_connection
    def list_webhooks(_admin: AdminDep, session: SessionDep) -> list[WebhookOut]:
        """Every active webhook. Secrets are never shown again."""
        hooks = session.scalars(  # nosemgrep: list-endpoint-without-limit
            select(Webhook).where(Webhook.active).order_by(Webhook.id).limit(MAX_WEBHOOKS)
        )
        return [_out(h) for h in hooks]

    @app.delete(
        "/admin/webhooks/{webhook_id}",
        status_code=204,
        responses={**AUTH_RESPONSES, **NOT_FOUND},
        tags=["webhooks"],
    )
    @releases_connection
    def delete_webhook(webhook_id: WebhookId, _admin: AdminDep, session: SessionDep) -> Response:
        """Stop sending to this webhook. Deliveries not yet sent are dropped."""
        hook = session.get(Webhook, webhook_id)
        if hook is None or not hook.active:
            raise HTTPException(404, "No such webhook")
        hook.active = False
        session.commit()
        return Response(status_code=204)

    @app.get(
        "/admin/webhooks/{webhook_id}/deliveries",
        response_model=list[WebhookDeliveryOut],
        responses={**AUTH_RESPONSES, **NOT_FOUND},
        tags=["webhooks"],
    )
    @releases_connection
    def list_deliveries(
        webhook_id: WebhookId,
        _admin: AdminDep,
        session: SessionDep,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> list[WebhookDeliveryOut]:
        """The latest deliveries to this webhook, newest first, with how each attempt went."""
        if session.get(Webhook, webhook_id) is None:
            raise HTTPException(404, "No such webhook")
        rows = session.scalars(
            select(WebhookDelivery)
            .where(WebhookDelivery.webhook_id == webhook_id)
            .order_by(WebhookDelivery.created_at.desc(), WebhookDelivery.id)
            .limit(limit)
        )
        return [
            WebhookDeliveryOut(
                id=d.id,
                event_type=d.event_type,
                created_at=d.created_at,
                attempts=d.attempts,
                delivered_at=d.delivered_at,
                gave_up_at=d.gave_up_at,
                next_attempt_at=None if d.delivered_at or d.gave_up_at else d.next_attempt_at,
                last_status=d.last_status,
                last_error=d.last_error,
            )
            for d in rows
        ]
