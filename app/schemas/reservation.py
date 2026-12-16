from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class Show(BaseModel):
    title: str
    theatre: str
    venue: str
    date: str
    time: str
    available: int
    capacity: int
    hold_minutes: int


class Booking(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr = Field(max_length=254)
    seats: int = Field(strict=True, ge=1, le=2147483647)

    @field_validator("name")
    @classmethod
    def printable_name(cls, value: str) -> str:
        if not value.isprintable():
            raise ValueError("Unesite ime i prezime bez kontrolnih znakova.")
        return value


class AdminBooking(Booking):
    confirmed: bool


class TicketKey(BaseModel):
    token: str = Field(pattern=r"^[a-zA-Z0-9_-]{43}$")


class Hold(BaseModel):
    expires_at: int
    contact_email: str
    contact_phone: str


class Ticket(BaseModel):
    expires_at: int
    id: int
    name: str
    seats: int
    status: Literal["pending", "confirmed", "expired"]


class AdminReservation(Ticket):
    email: str
    created_at: int
