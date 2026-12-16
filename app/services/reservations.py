import base64
import hashlib
import hmac
import secrets
import time

from typing import Literal

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import CursorResult, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Performance, Reservation
from app.schemas.reservation import AdminBooking, AdminReservation, Booking
from app.services.mail import send_sold_out, send_ticket

PHONE_CONFIRMATION_MIN_SEATS = 20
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
        raise HTTPException(404, "Rezervacija nije pronađena.")
    return row


def confirmed_ticket_link_key(row: Reservation) -> str:
    # The original link stays valid. Bind the second link to this ticket version
    # so reissuing or cancelling the ticket also revokes the admin-sent link.
    message = f"confirmed-ticket:{row.id}:{row.token_hash}".encode()
    signature = hmac.digest(get_settings().jwt_secret.encode(), message, "sha256")
    return f"{row.id}." + base64.urlsafe_b64encode(signature).decode().rstrip("=")


async def by_token(session: AsyncSession, token: str) -> Reservation:
    if "." in token:
        row = await session.get(Reservation, int(token.split(".", 1)[0]))
        if row and (not row.confirmed or not hmac.compare_digest(token, confirmed_ticket_link_key(row))):
            row = None
    else:
        row = await session.scalar(select(Reservation).where(Reservation.token_hash == digest(token)))
    if row is None:
        raise HTTPException(404, "Link do karte je neispravan ili više ne važi.")
    return row


def check_deadline(row: Reservation, now: int) -> None:
    if not row.confirmed and row.expires_at <= now:
        raise HTTPException(410, "Rok za potvrdu je istekao. Rezervišite mesta ponovo.")


async def confirm(session: AsyncSession, row: Reservation, now: int, *, admin: bool) -> AdminReservation:
    """The caller locks inventory before looking up the reservation."""
    check_deadline(row, now)
    if row.confirmed:
        return describe(row, now)
    if not admin and row.seats >= PHONE_CONFIRMATION_MIN_SEATS:
        raise HTTPException(403, "Ovu rezervaciju možete potvrditi samo telefonom.")
    row.confirmed = True
    if admin:
        await send_ticket(row, confirmed_ticket_link_key(row), HOLD_MINUTES)
    await session.commit()
    return describe(row, now)


async def save(
    session: AsyncSession, data: Booking, tasks: BackgroundTasks, reservation_id: int | None = None,
) -> tuple[Reservation, str | None]:
    now = await lock_inventory(session)
    room = await available(session, now, reservation_id)
    if data.seats > room:
        raise HTTPException(409, "Nema dovoljno slobodnih mesta. Izaberite manji broj mesta.")

    confirmed = isinstance(data, AdminBooking) and data.confirmed
    by_phone = data.seats >= PHONE_CONFIRMATION_MIN_SEATS
    newly_confirmed = False
    previous_seats = 0
    if reservation_id is None:
        row = Reservation(created_at=now, expires_at=now + HOLD_MS)
        session.add(row)
        rotate = True
    else:
        row = await by_id(session, reservation_id)
        if row.confirmed or row.expires_at > now:
            previous_seats = row.seats
        if confirmed:
            check_deadline(row, now)
            newly_confirmed = not row.confirmed
        new_hold = not confirmed and (row.confirmed or row.expires_at <= now)
        # A phone ticket link must never become a self-confirmation link.
        switch_to_email = not by_phone and row.seats >= PHONE_CONFIRMATION_MIN_SEATS
        rotate = new_hold or switch_to_email or row.email != data.email
        if rotate and not confirmed:
            row.expires_at = now + HOLD_MS

    row.name, row.email, row.seats, row.confirmed = data.name, data.email, data.seats, confirmed
    token = secrets.token_urlsafe(32) if rotate else None
    if token:
        row.token_hash = digest(token)
    await session.flush()

    phone_hold = by_phone and not confirmed
    if reservation_id is not None and not phone_hold and (token or newly_confirmed):
        # Deliver the new link before invalidating the previous one.
        await send_ticket(row, token or confirmed_ticket_link_key(row), HOLD_MINUTES)
    await session.commit()

    # Public submissions must not block other guests while waiting for email delivery.
    if reservation_id is None and not phone_hold:
        assert token is not None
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
    # Compare against the locked inventory snapshot. Editing an already full
    # performance without taking additional seats must not repeat the alert.
    if previous_seats < data.seats == room:
        tasks.add_task(send_sold_out)
    return row, token if phone_hold else None
