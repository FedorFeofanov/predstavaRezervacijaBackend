import secrets
from functools import lru_cache
from typing import Literal

from pydantic import Field, HttpUrl
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "sqlite+aiosqlite:///./app.db"
    jwt_secret: str = Field(default_factory=lambda: secrets.token_hex(32), min_length=32)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480
    debug: bool = False

    play_title: str = "Deda mraz protiv brze pošte"
    theatre: str = "Amfiteatar SPENS-a"
    venue: str = "SPENS, Novi Sad"
    show_date: str = "Utorak, 22.12.2026."
    show_time: str = "16.00"
    seat_capacity: int = Field(default=300, ge=1)
    frontend_url: HttpUrl = HttpUrl("http://localhost:5173")
    mail_mode: Literal["resend", "console"] = "resend"
    resend_api_key: str = Field(default="", repr=False)
    sender_email: str = ""
    contact_email: str = ""
    contact_phone: str = ""

    def ticket_url(self, token: str) -> str:
        return f"{str(self.frontend_url).rstrip('/')}/ticket#{token}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
