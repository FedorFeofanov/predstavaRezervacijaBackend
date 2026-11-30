from uuid import UUID

from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    nickname: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=6, max_length=72)


class LoginRequest(BaseModel):
    nickname: str
    password: str


class AuthResponse(BaseModel):
    token: str
    user_id: UUID
