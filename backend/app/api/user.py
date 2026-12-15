from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Response, status

from ..auth import AdminUser, AuthenticatedUser, CurrentUser, ManagerUser, is_manager, login_manager
from ..core.config import settings
from ..core.hashing import DUMMY_PASSWORD_HASH, Hasher
from ..models import User as UserModel
from ..repository import department_crud, user_crud
from ..repository.transaction import commit_or_rollback
from ..schemas import allfull, departments, users
from .dependencies import (
    DatabaseSession,
    LoginForm,
    PageLimit,
    PageOffset,
    PositivePathId,
)

router = APIRouter(
    prefix="/user",
    tags=["User"],
)


def _create_user_account(
    user_item: users.UserCreate,
    db: DatabaseSession,
    *,
    is_active: bool = True,
):
    """Create a regular account for both managed and self-registration flows."""
    db_user = user_crud.get_user_by_username(db, username=user_item.username)
    if db_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already registered",
        )
    _validate_user_department(db, user_item.department_id)
    hashed_password = Hasher.get_password_hash(
        user_item.password.get_secret_value()
    )
    return user_crud.create_user(
        db=db,
        user_item=user_item,
        hashed_password=hashed_password,
        is_active=is_active,
    )


@router.get(
    "/registration-departments",
    response_model=list[departments.Department],
)
def read_registration_departments(db: DatabaseSession):
    # Expose only department identifiers/names required by self-registration.
    return department_crud.get_departments(db)


@router.post(
    "/register",
    response_model=users.User,
    status_code=status.HTTP_201_CREATED,
)
def register_user(user_item: users.UserCreate, db: DatabaseSession):
    # Public registration creates an inactive account pending administrator approval.
    return _create_user_account(user_item, db, is_active=False)


@router.post("/", response_model=users.User)
def create_user(
    user_item: users.UserCreate,
    db: DatabaseSession,
    manager: AdminUser,
):
    # Bootstrap administrators are provisioned outside the public API, so
    # account creation can stay manager-only without a registration backdoor.
    return _create_user_account(user_item, db)


@router.get("/", response_model=list[users.User])
def get_users(
    db: DatabaseSession,
    manager: ManagerUser,
    skip: PageOffset = 0,
    limit: PageLimit = 100,
):
    return user_crud.get_users(db, skip=skip, limit=limit)


@router.get("/users-alldata", response_model=list[users.DataTotal])
def get_users_worklists_by_month(
    db: DatabaseSession,
    manager: ManagerUser,
):
    return user_crud.get_allusers_monthly(db)


@router.get("/get-dpuser", response_model=list[users.User])
def get_user_bydp(
    db: DatabaseSession,
    manager: ManagerUser,
):
    return user_crud.get_user_by_department(db, manager.department_id)


def _validate_user_department(db: DatabaseSession, department_id: int) -> None:
    if department_crud.get_department_by_id(db, department_id) is None:
        raise HTTPException(status_code=422, detail="Department does not exist")


def _validate_monitoring_permissions(
    user_item: users.UserAdminCreate | users.UserAdminUpdate,
    monitoring_only: bool,
) -> None:
    if monitoring_only and (user_item.is_superuser or user_item.checklistAll_permission == 1):
        raise HTTPException(
            status_code=422,
            detail="Monitoring-only access cannot be combined with administrator or IT permissions",
        )


@router.post(
    "/admin",
    response_model=users.User,
    status_code=status.HTTP_201_CREATED,
)
def admin_create_user(
    user_item: users.UserAdminCreate,
    db: DatabaseSession,
    manager: AdminUser,
):
    _validate_monitoring_permissions(user_item, user_item.monitoring_only)
    if user_crud.get_user_by_username(db, user_item.username):
        raise HTTPException(status_code=409, detail="Username already registered")
    _validate_user_department(db, user_item.department_id)
    password_hash = Hasher.get_password_hash(user_item.password.get_secret_value())
    return user_crud.create_admin_user(db, user_item, password_hash)


@router.put("/admin/{user_id}", response_model=users.User)
def admin_update_user(
    user_id: PositivePathId,
    user_item: users.UserAdminUpdate,
    db: DatabaseSession,
    manager: AdminUser,
):
    db_user = user_crud.get_user(db, user_id)
    if db_user is None:
        raise HTTPException(status_code=404, detail="User not found")
    monitoring_only = user_item.monitoring_only
    if monitoring_only is None:
        monitoring_only = db_user.monitoring_only
    _validate_monitoring_permissions(user_item, monitoring_only)
    duplicate = user_crud.get_user_by_username(db, user_item.username)
    if duplicate is not None and duplicate.id != user_id:
        raise HTTPException(status_code=409, detail="Username already registered")
    _validate_user_department(db, user_item.department_id)
    password_hash = (
        Hasher.get_password_hash(user_item.password.get_secret_value())
        if user_item.password is not None
        else None
    )
    return user_crud.update_admin_user(db, db_user, user_item, password_hash)


@router.delete("/admin/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def admin_delete_user(
    user_id: PositivePathId,
    db: DatabaseSession,
    manager: AdminUser,
) -> None:
    if manager.id == user_id:
        raise HTTPException(status_code=400, detail="You cannot delete your own account")
    db_user = user_crud.get_user(db, user_id)
    if db_user is None:
        raise HTTPException(status_code=404, detail="User not found")
    user_crud.delete_user(db, db_user)


@router.get("/my", response_model=allfull.UserFull)
def read_user_my(
    db: DatabaseSession,
    user: CurrentUser,
):
    return user_crud.get_user(db, user_id=user.id)


@router.post("/login", response_model=users.UserToken)
def login(data: LoginForm, db: DatabaseSession, response: Response):
    now = datetime.now(UTC)
    user = user_crud.get_user_by_username(db, username=data.username)
    # Always verify a hash, even for an unknown account, so username probing
    # cannot rely on a noticeably faster missing-user response.
    stored_hash = user.password if user else DUMMY_PASSWORD_HASH
    password_is_valid = Hasher.verify_password(data.password, stored_hash)
    locked_until = getattr(user, "locked_until", None) if user else None
    if locked_until is not None and locked_until.tzinfo is None:
        # SQLite drops timezone information; PostgreSQL keeps it. Normalize
        # either representation before comparing it with the UTC clock.
        locked_until = locked_until.replace(tzinfo=UTC)
    locked = bool(user and locked_until and locked_until > now)
    if not user or not password_is_valid or not user.is_active or locked:
        if user and not locked and user.is_active:
            user.failed_login_attempts = (getattr(user, "failed_login_attempts", 0) or 0) + 1
            if user.failed_login_attempts >= 5:
                user.locked_until = now + timedelta(minutes=15)
            if db is not None:
                commit_or_rollback(db)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Manager dashboards remain authenticated for four hours, while regular
    # accounts keep the shorter configured session lifetime.
    token_lifetime_minutes = (
        settings.MANAGER_ACCESS_TOKEN_EXPIRE_MINUTES
        if is_manager(user)
        else settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    access_token = login_manager.create_access_token(
        data={"sub": f"{user.id}:{getattr(user, 'auth_version', 0) or 0}"},
        expires=timedelta(minutes=token_lifetime_minutes),
    )
    user.token = access_token
    user.expiration = datetime.now(UTC) + timedelta(
        minutes=token_lifetime_minutes
    )
    # Bearer tokens must never be retained by browser or intermediary caches.
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    if hasattr(user, "failed_login_attempts"):
        user.failed_login_attempts = 0
        user.locked_until = None
    if db is not None:
        commit_or_rollback(db)
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(db: DatabaseSession, user: AuthenticatedUser) -> None:
    db_user = db.get(UserModel, user.id)
    if db_user is not None:
        db_user.auth_version = (db_user.auth_version or 0) + 1
        commit_or_rollback(db)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(data: users.PasswordChange, db: DatabaseSession, user: CurrentUser) -> None:
    db_user = db.get(UserModel, user.id)
    if db_user is None or not Hasher.verify_password(
        data.current_password.get_secret_value(), db_user.password
    ):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    db_user.password = Hasher.get_password_hash(data.new_password.get_secret_value())
    db_user.auth_version = (db_user.auth_version or 0) + 1
    commit_or_rollback(db)


@router.get("/{user_id}", response_model=allfull.UserFull)
def read_user(
    user_id: PositivePathId,
    db: DatabaseSession,
    manager: ManagerUser,
):
    db_user = user_crud.get_user(db, user_id=user_id)
    if db_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )
    return db_user
