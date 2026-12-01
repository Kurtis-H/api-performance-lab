"""The shop: merch, and adding products and promo codes (admin)."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api_common import (
    AUTH_RESPONSES,
    BAD_BODY,
    MAX_PAGE,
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

MERCH_PAGE = 50
# Ids are 32-bit: a bigger cursor would overflow the query (found by Schemathesis).
MAX_ID = 2**31 - 1


@dataclass(frozen=True)
class MerchPage:
    limit: int | None
    after: int


def make_merch_paging(enforce_limit: bool) -> Callable[..., MerchPage]:
    if enforce_limit:

        def paging(
            limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = MERCH_PAGE,
            after: Annotated[int, Query(ge=0, le=MAX_ID, description="Merch after this id")] = 0,
        ) -> MerchPage:
            return MerchPage(limit, after)

    else:
        # Problem: no_page_limit. Any limit is accepted, and all of it by default.
        def paging(  # type: ignore[misc]
            limit: Annotated[int | None, Query(ge=1, le=MAX_ID)] = None,
            after: Annotated[int, Query(ge=0, le=MAX_ID)] = 0,
        ) -> MerchPage:
            return MerchPage(limit, after)

    return paging


def add_routes(app: FastAPI, c: Context) -> None:
    SessionDep = Annotated[Session, Depends(c.get_session)]
    admin_user = c.admin_user
    merch_paging = make_merch_paging(enforce_limit=not c.settings.has("no_page_limit"))

    @app.get(
        "/products",
        response_model=list[ProductOut],
        responses={
            200: {
                "headers": {
                    "Link": {
                        "description": "The next page, as "
                        '`</products?limit=N&after=ID>; rel="next"`. Absent on the last page.',
                        "schema": {"type": "string"},
                    }
                }
            }
        },
        tags=["shop"],
    )
    @releases_connection
    def merch(
        response: Response,
        session: SessionDep,
        page: Annotated[MerchPage, Depends(merch_paging)],
    ) -> list[ProductOut]:
        """Merch, sold on its own or with seats, in pages of up to 100 by id.

        The list shape stays the same as before paging; the `Link` header says
        where the next page is. Paging by id (not offset) means merch added while
        a client pages through is never skipped or repeated.
        """
        limit = page.limit
        query = (
            select(Product)
            .where(Product.event_id.is_(None), Product.id > page.after)
            .order_by(Product.id)
        )
        rows = list(session.scalars(query if limit is None else query.limit(limit + 1)))
        if limit is not None and len(rows) > limit:
            rows = rows[:limit]
            response.headers["Link"] = f'</products?limit={limit}&after={rows[-1].id}>; rel="next"'
        return [_product_out(p) for p in rows]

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
