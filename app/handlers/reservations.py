import csv
from datetime import UTC, datetime
from io import StringIO

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select

from app.config import get_settings
from app.dependencies import SessionDep, require_admin
from app.models import Reservation
from app.schemas.reservation import AdminBooking, AdminReservation, Booking, Hold, Show, Ticket, TicketKey
from app.services.reservations import (
    HOLD_MINUTES, available, by_id, by_token, describe, lock_inventory, now_ms, save,
)

router = APIRouter(tags=["reservations"])
admin = APIRouter(prefix="/admin/reservations", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/show")
async def get_show(session: SessionDep) -> Show:
    settings = get_settings()
    return Show(title=settings.play_title, theatre=settings.theatre, venue=settings.venue,
                date=settings.show_date, time=settings.show_time, capacity=settings.seat_capacity,
                available=await available(session, now_ms()), hold_minutes=HOLD_MINUTES)


@router.post("/reservations", status_code=201)
async def reserve(body: Booking, session: SessionDep) -> Hold:
    row = await save(session, body)
    settings = get_settings()
    return Hold(
        expires_at=row.expires_at,
        contact_email=settings.contact_email.strip(),
        contact_phone=settings.contact_phone.strip(),
    )


@router.post("/ticket", response_model=Ticket)
async def get_ticket(body: TicketKey, session: SessionDep):
    return describe(await by_token(session, body.token), now_ms())


@router.post("/ticket/confirm", response_model=Ticket)
async def confirm_ticket(body: TicketKey, session: SessionDep):
    now = await lock_inventory(session)
    row = await by_token(session, body.token)
    if not row.confirmed and row.expires_at <= now:
        raise HTTPException(410, "Rok za potvrdu je istekao. Rezervišite mesta ponovo.")
    row.confirmed = True
    await session.commit()
    return describe(row, now)


@admin.get("")
async def list_reservations(session: SessionDep) -> list[AdminReservation]:
    rows = await session.scalars(select(Reservation).order_by(Reservation.id.desc()))
    now = now_ms()
    return [describe(row, now) for row in rows]


@admin.post("", status_code=201)
async def create_reservation(body: AdminBooking, session: SessionDep) -> AdminReservation:
    return describe(await save(session, body), now_ms())


@admin.put("/{reservation_id}")
async def edit_reservation(reservation_id: int, body: AdminBooking, session: SessionDep) -> AdminReservation:
    return describe(await save(session, body, reservation_id), now_ms())


@admin.delete("/{reservation_id}", status_code=204)
async def delete_reservation(reservation_id: int, session: SessionDep):
    await lock_inventory(session)
    await session.delete(await by_id(session, reservation_id))
    await session.commit()


def cell(value: str) -> str:
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


def timestamp(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, UTC).isoformat(timespec="seconds")


@admin.get("/export", responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}},
           response_class=Response)
async def export_reservations(session: SessionDep) -> Response:
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["Karta", "Ime i prezime", "Imejl", "Broj mesta", "Status",
                     "Vreme rezervacije (UTC)", "Rok za potvrdu (UTC)"])
    statuses = {"confirmed": "Potvrđena", "pending": "Čeka potvrdu", "expired": "Istekla"}
    for row in await list_reservations(session):
        writer.writerow([f"#{row.id:03d}", cell(row.name), cell(row.email), row.seats, statuses[row.status],
                         timestamp(row.created_at), "" if row.status == "confirmed" else timestamp(row.expires_at)])
    return Response(output.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="rezervacije.csv"'})
