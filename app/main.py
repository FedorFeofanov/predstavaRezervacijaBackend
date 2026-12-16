from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.dependencies import require_admin
from app.exceptions import InvalidCredentialsError, InvalidTokenError, UserNotFoundError
from app.handlers import auth, reservations, users

app = FastAPI(title="Theatre box office", generate_unique_id_function=lambda route: route.name)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[str(get_settings().frontend_url).rstrip("/")],
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def prevent_caching(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


def _error(status_code: int, detail: str, headers: dict[str, str] | None = None):
    async def handler(_: Request, __: Exception) -> JSONResponse:
        return JSONResponse({"detail": detail}, status_code=status_code, headers=headers)

    return handler


app.add_exception_handler(InvalidCredentialsError, _error(401, "Pogrešno korisničko ime ili lozinka."))
app.add_exception_handler(InvalidTokenError, _error(401, "Prijavite se ponovo.", {"WWW-Authenticate": "Bearer"}))
app.add_exception_handler(UserNotFoundError, _error(404, "Korisnik nije pronađen."))

app.include_router(auth.router)
app.include_router(users.router, dependencies=[Depends(require_admin)])
app.include_router(reservations.router)
app.include_router(reservations.admin)
