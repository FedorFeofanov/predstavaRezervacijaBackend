from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User


class UserRepository:

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, user_id: UUID) -> User | None:
        return await self.session.get(User, user_id)

    async def get_by_nickname(self, nickname: str) -> User | None:
        result = await self.session.execute(select(User).where(User.nickname == nickname))
        return result.scalar_one_or_none()

    async def create(self, nickname: str, password_hash: str) -> User:
        user = User(nickname=nickname, password_hash=password_hash)
        self.session.add(user)
        await self.session.flush()
        return user
