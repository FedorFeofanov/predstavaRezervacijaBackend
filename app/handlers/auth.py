from fastapi import APIRouter, status

from app.dependencies import AuthServiceDep
from app.schemas.auth import AuthResponse, LoginRequest, RegisterRequest

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterRequest, service: AuthServiceDep) -> AuthResponse:
    return await service.register(body.nickname, body.password)


@router.post("/login", response_model=AuthResponse)
async def login(body: LoginRequest, service: AuthServiceDep) -> AuthResponse:
    return await service.login(body.nickname, body.password)
