"""The shop: merch, and adding products and promo codes (admin)."""

from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api_common import (
    AUTH_RESPONSES,
    BAD_BODY,
    AuthUser,
    _product_out,
    _require_event,
    releases_connection,
)
from app.context import Context
from app.db import (
    Product,
    PromoCode,
)
from app.schemas import (
    Problem,
    ProductIn,
    ProductOut,
    PromoIn,
)


def add_routes(app: FastAPI, c: Context) -> None:
    SessionDep = Annotated[Session, Depends(c.get_session)]
    admin_user = c.admin_user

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
