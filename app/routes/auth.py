"""Signing in with an email and password: sign-up, sign-in, sign-out, password change."""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy import exc as sa_exc
from sqlalchemy.orm import Session

from app import auth
from app.api_common import (
    AUTH_RESPONSES,
    AUTH_THROTTLED,
    BAD_BODY,
    LOGIN_FAILURES,
    AuthUser,
    releases_connection,
)
from app.context import Context
from app.db import (
    AuthSession,
    Signup,
    User,
)
from app.ratelimit import RateLimiter
from app.schemas import (
    AccountOut,
    LoginIn,
    PasswordChangeIn,
    Problem,
    RegisterIn,
    SessionOut,
    SignupConfirmIn,
    SignupOut,
)


def add_routes(app: FastAPI, c: Context) -> None:
    BearerDep = Annotated[HTTPAuthorizationCredentials | None, Depends(c.bearer_scheme)]
    SessionDep = Annotated[Session, Depends(c.get_session)]
    UserDep = Annotated[AuthUser, Depends(c.current_user)]
    account_failures = c.account_failures
    auth_failures = c.auth_failures
    current_user = c.current_user
    login_failures = c.login_failures
    passwords = c.passwords
    settings = c.settings
    signups = c.signups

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

    CHECK_EMAIL = "Check your email to finish signing up. The link works for {hours} hours."
    BAD_LINK = "That sign-up link is wrong, used or expired. Sign up again for a new one."

    def _sign_up_limits(request: Request, body: RegisterIn) -> str:
        """The checks every sign-up passes first; returns the normalized email.

        A refused password doesn't use up a sign-up: someone trying a few short
        passwords shouldn't be locked out for an hour. Every other sign-up
        counts, whether the email is taken or not.
        """
        client = _client(request)
        wait = signups.peek(client)
        if wait is not None:
            raise _too_many(wait, "Too many new accounts from here; try again later")
        email = auth.normalize_email(body.email)
        problem = auth.password_problem(body.password, email)
        if problem is not None:
            raise HTTPException(400, problem)
        wait = signups.check(client)
        if wait is not None:
            raise _too_many(wait, "Too many new accounts from here; try again later")
        return email

    @app.post(
        "/auth/signup",
        status_code=202,
        response_model=SignupOut,
        responses={**BAD_BODY, **TOO_MANY},
        tags=["auth"],
    )
    @releases_connection
    def signup(body: RegisterIn, request: Request, session: SessionDep) -> SignupOut:
        """Start a sign-up: the account is made when the emailed link is used.

        The answer is the same whether or not the email already has an account
        (pentest BP-13). A new address gets a confirmation link; one with an
        account gets a note saying so. Passwords: 12 to 128 characters, not a
        common one, and not the email address; a refused one is a 400.
        """
        email = _sign_up_limits(request, body)
        # Hashed either way, so a taken email doesn't answer faster.
        password_hash = passwords.hash(body.password)
        taken = session.scalar(select(User.id).where(func.lower(User.email) == email))
        expires = datetime.now(UTC) + timedelta(hours=settings.signup_link_hours)
        if taken is None:
            token, digest = auth.new_token()
            session.add(
                Signup(
                    email=email,
                    name=body.name.strip(),
                    password_hash=password_hash,
                    token=token,
                    token_hash=digest,
                    expires_at=expires,
                )
            )
        else:
            session.add(Signup(email=email, name=body.name.strip(), expires_at=expires))
        session.commit()
        return SignupOut(detail=CHECK_EMAIL.format(hours=settings.signup_link_hours))

    @app.post(
        "/auth/signup/confirm",
        status_code=201,
        response_model=SessionOut,
        responses={
            **BAD_BODY,
            409: {"model": Problem, "description": "The email got an account meanwhile"},
        },
        tags=["auth"],
    )
    @releases_connection
    def confirm_signup(body: SignupConfirmIn, session: SessionDep) -> SessionOut:
        """Finish a sign-up with the token from its email: makes the account and signs in.

        A token works once. A wrong, used or expired one gets 400.
        """
        pending = session.scalar(
            select(Signup)
            .where(
                Signup.token_hash == auth.token_hash(body.token),
                Signup.confirmed_at.is_(None),
                Signup.password_hash.is_not(None),
                Signup.expires_at > func.now(),
            )
            .with_for_update()
        )
        if pending is None:
            raise HTTPException(400, BAD_LINK)
        password_hash = pending.password_hash
        assert password_hash is not None
        pending.confirmed_at = datetime.now(UTC)
        pending.password_hash = None
        if session.scalar(select(User.id).where(func.lower(User.email) == pending.email)):
            # Two sign-ups for one address, both confirmed: the first one won.
            session.commit()
            raise HTTPException(409, "That email has an account now. Sign in instead.")
        user = User(
            name=pending.name,
            email=pending.email,
            password_hash=password_hash,
            is_admin=False,
            is_support=False,
        )
        session.add(user)
        try:
            session.flush()
        except sa_exc.IntegrityError:
            session.rollback()  # confirmed twice at once
            raise HTTPException(409, "That email has an account now. Sign in instead.") from None
        out = _start_session(session, user)
        session.commit()
        return out

    @app.post(
        "/auth/register",
        status_code=201,
        deprecated=True,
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
        """Deprecated: use /auth/signup. Create an account and sign in at once.

        Says when an email already has an account (pentest BP-13), so it goes
        away once the apps sign up through /auth/signup. Passwords: 12 to 128
        characters, not a common one, and not the email address."""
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
