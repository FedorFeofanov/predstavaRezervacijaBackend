from fastapi import APIRouter

from app.dependencies import AuthServiceDep
from app.schemas.auth import AuthResponse, LoginRequest

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
async def login(body: LoginRequest, service: AuthServiceDep) -> AuthResponse:
    return await service.login(body.nickname, body.password)
