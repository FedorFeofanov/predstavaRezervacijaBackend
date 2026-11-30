from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from app.database import init_db
from app.dependencies import get_current_user_id
from app.exceptions import (
    InvalidCredentialsError,
    InvalidTokenError,
    NicknameTakenError,
    UserNotFoundError,
)
from app.handlers import auth, users


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_db()
    yield


app = FastAPI(title="Hackathon API", lifespan=lifespan)


# удалить НАХУЙ как лимиты обновятся и использовать Result паттерн (?)
def _error(status_code: int, detail: str, headers: dict[str, str] | None = None):
    async def handler(_: Request, __: Exception) -> JSONResponse:
        return JSONResponse({"detail": detail}, status_code=status_code, headers=headers)

    return handler


app.add_exception_handler(NicknameTakenError, _error(409, "Nickname already taken"))
app.add_exception_handler(
    InvalidCredentialsError, _error(401, "Invalid nickname or password")
)
app.add_exception_handler(
    InvalidTokenError,
    _error(401, "Invalid or missing token", {"WWW-Authenticate": "Bearer"}),
)
app.add_exception_handler(UserNotFoundError, _error(404, "User not found"))
#-------


protected = [Depends(get_current_user_id)]
app.include_router(auth.router)
app.include_router(users.router, dependencies=protected)
