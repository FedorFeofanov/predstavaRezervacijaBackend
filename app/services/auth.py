from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.exceptions import InvalidCredentialsError, NicknameTakenError
from app.repositories import UserRepository
from app.schemas.auth import AuthResponse
from app.security import create_access_token, hash_password, verify_password


class AuthService:
    def __init__(self, session: AsyncSession, users: UserRepository) -> None:
        self.session = session
        self.users = users

    async def register(self, nickname: str, password: str) -> AuthResponse:
        existing_user = await self.users.get_by_nickname(nickname)
        if existing_user:
            raise NicknameTakenError

        password_hash = await hash_password(password)
        user = await self.users.create(nickname, password_hash)
        await self.session.commit()
        return AuthResponse(token=create_access_token(user.id), user_id=user.id)

    async def login(self, nickname: str, password: str) -> AuthResponse:
        user = await self.users.get_by_nickname(nickname)
        if user is None or not await verify_password(password, user.password_hash):
            raise InvalidCredentialsError
        return AuthResponse(token=create_access_token(user.id), user_id=user.id)
