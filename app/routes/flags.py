"""Feature flags: which are on for the caller, and setting them (admin)."""

from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Path

from app import flags as feature_flags
from app.api_common import (
    AUTH_RESPONSES,
    BAD_BODY,
    AuthUser,
)
from app.context import Context
from app.schemas import (
    FlagIn,
    FlagOut,
    Problem,
)


def add_routes(app: FastAPI, c: Context) -> None:
    admin_user = c.admin_user
    flags = c.flags
    optional_user = c.optional_user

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
