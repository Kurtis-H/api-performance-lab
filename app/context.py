"""What the routes share: settings, the database, limits and dependencies.

create_app builds one Context and hands it to each area's add_routes, so the
routes are in their own modules (app/routes/) but share one set of limiters,
caches and dependencies, as they did when they all lived in create_app.
"""

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi.security import HTTPBearer
from sqlalchemy import Engine

from app import auth
from app import flags as feature_flags
from app.cache import TTLCache
from app.config import Settings
from app.ratelimit import RateLimiter
from app.schemas import EventStats


@dataclass(frozen=True)
class Context:
    settings: Settings
    engine: Engine
    flags: feature_flags.Flags
    passwords: auth.Passwords
    stats_cache: TTLCache[EventStats]
    debug_buffer: list[Any] | deque[Any]
    # Limits (app/ratelimit.py): wrong sign-ins per address, per account and
    # address, and per account; sign-ups per address; wrong promo codes and
    # refused cards per buyer.
    auth_failures: RateLimiter
    login_failures: RateLimiter
    account_failures: RateLimiter
    signups: RateLimiter
    promo_failures: RateLimiter
    card_failures: RateLimiter
    # Dependencies and the helpers more than one area uses.
    get_session: Callable[..., Any]
    current_user: Callable[..., Any]
    optional_user: Callable[..., Any]
    admin_user: Callable[..., Any]
    support_user: Callable[..., Any]
    paging_dep: Callable[..., Any]
    bearer_scheme: HTTPBearer
    require_flag: Callable[..., None]
    flag_on: Callable[..., bool]
    cancel: Callable[..., Any]
    lock_order: Callable[..., Any]
