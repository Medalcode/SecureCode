import hashlib
import hmac
import ipaddress
import os
from collections.abc import Generator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import urlparse
from uuid import UUID

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from securecode.adapters.postgres.repository import PostgresEvaluationRepository
from securecode.ports.evaluation_repository import EvaluationRepository


def _normalize_database_url(url: str) -> str:
    """
    Normalize a database URL to the format expected by SQLAlchemy.

    Some providers return ``postgres://`` or a bare ``postgresql://`` URL.
    The production image intentionally ships ``psycopg2-binary`` (not the
    separate psycopg v3 package), so PostgreSQL URLs must explicitly select
    the matching SQLAlchemy dialect.  Other schemes stay untouched.
    """
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


def _is_postgres_url(url: str) -> bool:
    """Return True if the URL targets a PostgreSQL dialect."""
    return url.startswith("postgresql")


def get_database_url() -> str:
    db_url = os.environ.get("DATABASE_URL")
    if not db_url:
        raise ValueError("DATABASE_URL environment variable is not set")
    # Secret-manager CLI input can retain a terminal newline. Never pass it to
    # SQLAlchemy because query values such as sslmode become invalid.
    return _normalize_database_url(db_url.strip())


# We will lazily initialize the engine
_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    global _engine, _SessionLocal
    if _engine is None:
        db_url = get_database_url()

        if _is_postgres_url(db_url):
            # pool_pre_ping: validates that connections retrieved from the pool
            # are still alive before use.  Critical for Cloud Run / serverless
            # environments where the PostgreSQL server (e.g. Supabase) may have
            # closed idle TCP connections while the container was throttled.
            #
            # pool_recycle: forces SQLAlchemy to discard and re-open connections
            # older than 300 s, preventing stale-connection errors after
            # prolonged inactivity periods common in Cloud Run.
            _engine = create_engine(
                db_url,
                pool_pre_ping=True,
                pool_recycle=300,
                connect_args={"connect_timeout": 2},
            )
        else:
            # SQLite (used in tests and local development): keep defaults.
            # pool_pre_ping and pool_recycle are not needed and may cause
            # incompatibilities with SQLite's single-writer model.
            _engine = create_engine(db_url)

        _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=_engine)
        # Note: We do not call drop_all or create_all here. Schema management
        # is outside the scope of API route execution.
    return _engine


def get_db_session() -> Generator[Session, None, None]:
    get_engine()  # Ensure initialization
    session_factory = _SessionLocal
    if session_factory is None:  # Defensive guard for static analysis and startup failures.
        raise RuntimeError("Database session factory is not initialized")
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


def get_evaluation_repository(session: Session | None = None) -> EvaluationRepository:
    # Allows overriding for testing, otherwise relies on get_db_session
    if session is None:
        raise ValueError("Session required")
    return PostgresEvaluationRepository(session)


def get_github_token() -> str | None:
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        # We allow none and it will result in UNKNOWN or 401 later in the adapter
        return None
    return token


from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer

from securecode.adapters.postgres.models import User, UserSession
from securecode.api.security import decode_access_token
from securecode.domain.roles import is_platform_admin

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token")

SESSION_COOKIE_NAME = "securecode_session"
CSRF_COOKIE_NAME = "securecode_csrf"
CSRF_HEADER_NAME = "X-CSRF-Token"
_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    user: User
    jti: str
    mode: str


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _credentials_exception(mode: str) -> HTTPException:
    headers = {"WWW-Authenticate": "Bearer"} if mode == "bearer" else None
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers=headers,
    )


def _trusted_proxy_networks() -> tuple[ipaddress._BaseNetwork, ...]:
    raw = os.environ.get("TRUSTED_PROXY_CIDRS", "")
    networks: list[ipaddress._BaseNetwork] = []
    for item in raw.split(","):
        value = item.strip()
        if not value:
            continue
        try:
            networks.append(ipaddress.ip_network(value, strict=False))
        except ValueError:
            continue
    return tuple(networks)


def _is_trusted_proxy(request: Request) -> bool:
    if os.environ.get("TRUST_PROXY_HEADERS", "false").lower() != "true":
        return False
    peer = request.client.host if request.client else None
    if not peer:
        return False
    try:
        peer_ip = ipaddress.ip_address(peer)
    except ValueError:
        return False
    networks = _trusted_proxy_networks()
    return bool(networks) and any(peer_ip in network for network in networks)


def _request_origin(request: Request) -> tuple[str, str, int]:
    scheme = request.url.scheme
    host = request.url.hostname
    port = request.url.port or (443 if scheme == "https" else 80)
    if _is_trusted_proxy(request):
        forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",", 1)[0].strip().lower()
        forwarded_host = request.headers.get("x-forwarded-host", "").split(",", 1)[0].strip()
        if forwarded_proto in {"http", "https"}:
            scheme = forwarded_proto
        if forwarded_host:
            parsed_host = urlparse(f"//{forwarded_host}", scheme=scheme)
            if parsed_host.hostname:
                host = parsed_host.hostname
                port = parsed_host.port or (443 if scheme == "https" else 80)
    if not host:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Origen no permitido")
    return scheme, host, port


def _same_origin(origin: str, request: Request) -> bool:
    parsed = urlparse(origin)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    req_scheme, req_host, req_port = _request_origin(request)
    try:
        origin_port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        return False
    if (
        parsed.scheme == req_scheme
        and parsed.hostname.lower() == req_host.lower()
        and origin_port == req_port
    ):
        return True

    # An HTTPS endpoint can be terminated by an ingress before reaching the
    # application over HTTP. Only accept an explicitly configured public HTTPS
    # origin whose hostname also matches the request Host; do not trust client
    # forwarded headers or turn the CORS list into cross-origin cookie access.
    if parsed.scheme != "https" or parsed.username or parsed.password or parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        return False
    request_host = request.url.hostname
    if not request_host or request_host.lower() != parsed.hostname.lower():
        return False
    if request.url.port not in {None, 443}:
        return False
    configured = [os.environ.get("PUBLIC_APP_URL", ""), *os.environ.get("CORS_ORIGINS", "").split(",")]
    for value in configured:
        try:
            candidate = urlparse(value.strip())
            candidate_port = candidate.port or 443
        except ValueError:
            continue
        if (candidate.scheme == "https" and candidate.hostname
                and not candidate.username and not candidate.password
                and candidate.hostname.lower() == parsed.hostname.lower()
                and candidate_port == origin_port):
            return True
    return False


def require_same_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if not origin or not _same_origin(origin, request):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Origen no permitido")


def _validate_csrf(request: Request, user_session: UserSession) -> None:
    require_same_origin(request)
    csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME)
    csrf_header = request.headers.get(CSRF_HEADER_NAME)
    if not csrf_cookie or not csrf_header:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Token CSRF requerido")
    if not hmac.compare_digest(csrf_cookie, csrf_header):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Token CSRF inválido")
    stored_hash = getattr(user_session, "csrf_token_hash", None)
    if not stored_hash:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Sesión sin protección CSRF")
    expected_hash = hashlib.sha256(csrf_cookie.encode()).hexdigest()
    if not hmac.compare_digest(str(stored_hash), expected_hash):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Token CSRF inválido")


def get_authenticated_principal(
    request: Request,
    session: Annotated[Session, Depends(get_db_session)],
) -> AuthenticatedPrincipal:
    authorization = request.headers.get("authorization")
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise _credentials_exception("bearer")
        mode = "bearer"
        credential = token.strip()
    else:
        mode = "cookie"
        credential = request.cookies.get(SESSION_COOKIE_NAME, "")

    if not credential:
        raise _credentials_exception(mode)
    payload = decode_access_token(credential)
    if payload is None:
        raise _credentials_exception(mode)

    try:
        user_uuid = UUID(payload.sub)
    except (TypeError, ValueError):
        raise _credentials_exception(mode) from None

    user_session = session.query(UserSession).filter(
        UserSession.jti == payload.jti,
        UserSession.user_id == user_uuid,
        UserSession.revoked_at.is_(None),
    ).first()
    if user_session is None or _as_utc(user_session.expires_at) <= datetime.now(UTC):
        raise _credentials_exception(mode)

    if mode == "cookie" and request.method.upper() in _UNSAFE_METHODS:
        _validate_csrf(request, user_session)

    user = session.query(User).filter(User.id == user_uuid).first()
    if user is None:
        raise _credentials_exception(mode)
    if not user.active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Inactive user",
            headers={"WWW-Authenticate": "Bearer"} if mode == "bearer" else None,
        )

    request.state.auth_mode = mode
    request.state.session_jti = payload.jti
    return AuthenticatedPrincipal(user=user, jti=payload.jti, mode=mode)


def get_current_user(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_authenticated_principal)],
) -> User:
    return principal.user


def require_platform_admin(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Allow global operations only to internal SecureCode operators."""
    if not is_platform_admin(getattr(current_user, "role", None)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Platform administrator role required")
    return current_user


# Temporary import compatibility for modules not yet moved to the explicit name.
# New routes must depend on ``require_platform_admin``.
require_admin = require_platform_admin
