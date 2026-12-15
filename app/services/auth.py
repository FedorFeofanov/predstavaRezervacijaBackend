from app.exceptions import InvalidCredentialsError
from app.repositories import UserRepository
from app.schemas.auth import AuthResponse
from app.security import create_access_token, verify_password


class AuthService:
    def __init__(self, users: UserRepository) -> None:
        self.users = users

    async def login(self, nickname: str, password: str) -> AuthResponse:
        user = await self.users.get_by_nickname(nickname)
        if (user is None or not user.is_admin or len(password.encode()) > 72
                or not await verify_password(password, user.password_hash)):
            raise InvalidCredentialsError
        return AuthResponse(token=create_access_token(user.id), user_id=user.id)
