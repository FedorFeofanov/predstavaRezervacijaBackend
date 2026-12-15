from typing import Annotated
from uuid import UUID

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.exceptions import InvalidTokenError
from app.repositories import UserRepository
from app.security import decode_access_token
from app.services.auth import AuthService
from app.services.user import UserService

SessionDep = Annotated[AsyncSession, Depends(get_session)]


# ---------- repositories / services ----------
def get_user_repository(session: SessionDep) -> UserRepository:
    return UserRepository(session)


UserRepoDep = Annotated[UserRepository, Depends(get_user_repository)]


def get_auth_service(users: UserRepoDep) -> AuthService:
    return AuthService(users)


def get_user_service(users: UserRepoDep) -> UserService:
    return UserService(users)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
UserServiceDep = Annotated[UserService, Depends(get_user_service)]


# ---------- авторизация ----------
bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user_id(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> UUID:
    if credentials is None:
        raise InvalidTokenError
    return decode_access_token(credentials.credentials)


CurrentUserId = Annotated[UUID, Depends(get_current_user_id)]


async def require_admin(user_id: CurrentUserId, users: UserRepoDep) -> None:
    user = await users.get_by_id(user_id)
    if not user or not user.is_admin:
        raise InvalidTokenError
