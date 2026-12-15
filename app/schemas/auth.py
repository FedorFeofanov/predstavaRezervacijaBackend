from uuid import UUID

from pydantic import BaseModel


class LoginRequest(BaseModel):
    nickname: str
    password: str


class AuthResponse(BaseModel):
    token: str
    user_id: UUID
