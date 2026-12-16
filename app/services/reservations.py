import hashlib
import secrets
import time

from typing import Literal

from fastapi import HTTPException
from sqlalchemy import CursorResult, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Performance, Reservation
from app.schemas.reservation import AdminBooking, AdminReservation, Booking
from app.services.mail import send_ticket

HOLD_MINUTES = 15
HOLD_MS = HOLD_MINUTES * 60_000


def now_ms() -> int:
    return time.time_ns() // 1_000_000


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def lock_inventory(session: AsyncSession) -> int:
    # Take a write lock even on SQLite, where SELECT FOR UPDATE is ignored.
    result = await session.execute(update(Performance).where(Performance.id == 1).values(id=1))
    assert isinstance(result, CursorResult)
    if result.rowcount != 1:
        raise RuntimeError("Missing performance. Run alembic upgrade head.")
    return now_ms()


async def available(session: AsyncSession, now: int, exclude: int | None = None) -> int:
    query = select(func.sum(Reservation.seats)).where(
        or_(Reservation.confirmed, Reservation.expires_at > now)
    )
    if exclude is not None:
        query = query.where(Reservation.id != exclude)
    return max(0, get_settings().seat_capacity - (await session.scalar(query) or 0))


def describe(row: Reservation, now: int) -> AdminReservation:
    status: Literal["pending", "confirmed", "expired"] = (
        "confirmed" if row.confirmed else ("pending" if row.expires_at > now else "expired")
    )
    return AdminReservation(id=row.id, email=row.email, name=row.name, seats=row.seats,
                            created_at=row.created_at, expires_at=row.expires_at, status=status)


async def by_id(session: AsyncSession, reservation_id: int) -> Reservation:
    row = await session.get(Reservation, reservation_id)
    if row is None:
        raise HTTPException(404, "Reservation not found.")
    return row


async def by_token(session: AsyncSession, token: str) -> Reservation:
    row = await session.scalar(select(Reservation).where(Reservation.token_hash == digest(token)))
    if row is None:
        raise HTTPException(404, "This ticket link is invalid or has been cancelled.")
    return row


async def save(session: AsyncSession, data: Booking, reservation_id: int | None = None) -> Reservation:
    now = await lock_inventory(session)
    if data.seats > await available(session, now, reservation_id):
        raise HTTPException(409, "There are not enough seats left. Please choose fewer seats.")

    confirmed = isinstance(data, AdminBooking) and data.confirmed
    if reservation_id is None:
        row = Reservation(created_at=now, expires_at=now + HOLD_MS)
        session.add(row)
        rotate = True
    else:
        row = await by_id(session, reservation_id)
        new_hold = not confirmed and (row.confirmed or row.expires_at <= now)
        rotate = row.email != data.email or new_hold
        if rotate and not confirmed:
            row.expires_at = now + HOLD_MS

    row.name, row.email, row.seats, row.confirmed = data.name, data.email, data.seats, confirmed
    if rotate:
        token = secrets.token_urlsafe(32)
        row.token_hash = digest(token)
    await session.flush()

    if reservation_id is not None:
        # Deliver a changed address or a fresh hold before invalidating the previous link.
        if rotate:
            await send_ticket(row, token, HOLD_MINUTES)
        await session.commit()
    else:
        # Public submissions must not block other guests while waiting for Brevo.
        await session.commit()
        try:
            await send_ticket(row, token, HOLD_MINUTES)
        except HTTPException:
            await lock_inventory(session)
            await session.execute(delete(Reservation).where(
                Reservation.id == row.id, Reservation.token_hash == digest(token),
                Reservation.confirmed == confirmed, Reservation.name == data.name,
                Reservation.seats == data.seats,
            ))
            await session.commit()
            raise
    return row
