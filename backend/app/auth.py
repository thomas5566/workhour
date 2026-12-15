from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi_login import LoginManager
from sqlalchemy import select

from .core.config import settings
from .database import SessionLocal
from .models import User

# Keep every authentication failure standards-compliant and indistinguishable.
authentication_error = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Invalid credentials",
    headers={"WWW-Authenticate": "Bearer"},
)
login_manager = LoginManager(
    settings.SECRET_KEY,
    "/api/user/login",
    algorithm=settings.ALGORITHM,
    not_authenticated_exception=authentication_error,
)


# fastapi-login 1.x exposes a decorator factory, so calling it is required to
# register this callback before any Bearer token can load its user.
@login_manager.user_loader()
def get_user(user_id: str) -> User | None:
    try:
        # The subject is ``<user id>:<auth version>``.  Keeping the version in
        # the subject lets fastapi-login's user loader enforce revocation.
        parts = str(user_id).split(":", 1)
        parsed_user_id = int(parts[0])
        token_version = int(parts[1]) if len(parts) == 2 else 0
    except (TypeError, ValueError):
        return None

    with SessionLocal() as db:
        # Revoked users must stop authenticating even if their token is valid.
        user = db.scalar(
            select(User).where(
                User.id == parsed_user_id,
                User.is_active.is_(True),
            )
        )
        if user is None or token_version != (user.auth_version or 0):
            return None
        return user


AuthenticatedUser = Annotated[User, Depends(login_manager)]


def require_workhour_access(user: AuthenticatedUser) -> User:
    """Limit monitoring-only accounts to the explicitly permitted APIs."""
    if user.monitoring_only:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account has read-only monitoring access",
        )
    return user


CurrentUser = Annotated[User, Depends(require_workhour_access)]


def is_manager(user: User) -> bool:
    # ``ManagerUser`` is a legacy dependency name.  Administrative/reporting
    # APIs are restricted to real system administrators; IT inventory access
    # is handled separately by ``ITUser`` below.
    return bool(user.is_superuser)


def is_it_user(user: User) -> bool:
    return bool(user.is_superuser or user.checklistAll_permission == 1)


def require_manager(user: CurrentUser) -> User:
    if is_manager(user):
        return user
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Administrator permission required",
    )


ManagerUser = Annotated[User, Depends(require_manager)]


def require_monitoring_access(user: AuthenticatedUser) -> User:
    if user.monitoring_only or is_manager(user):
        return user
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Monitoring permission required",
    )


MonitoringUser = Annotated[User, Depends(require_monitoring_access)]


def require_it_user(user: CurrentUser) -> User:
    if is_it_user(user):
        return user
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="IT permission required",
    )


ITUser = Annotated[User, Depends(require_it_user)]


def require_admin(user: CurrentUser) -> User:
    """Require a true administrator for account and secret management."""
    if user.is_superuser:
        return user
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Administrator permission required",
    )


AdminUser = Annotated[User, Depends(require_admin)]


def ensure_owner_or_manager(user: User, owner_id: int) -> None:
    if user.id == owner_id or is_manager(user):
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You do not have permission to access this resource",
    )
