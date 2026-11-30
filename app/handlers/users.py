from fastapi import APIRouter

from app.dependencies import CurrentUserId, UserServiceDep
from app.schemas.user import UserResponse

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserResponse)
async def me(user_id: CurrentUserId, service: UserServiceDep):
    return await service.get(user_id)
