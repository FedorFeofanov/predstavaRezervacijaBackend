import csv
from datetime import UTC, datetime
from io import StringIO

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response
from sqlalchemy import select

from app.config import get_settings
from app.dependencies import SessionDep, require_admin
from app.models import Reservation
from app.schemas.reservation import AdminBooking, AdminReservation, Booking, GuestTicket, Hold, Show, Ticket, TicketKey
from app.services.reservations import (
    HOLD_MINUTES, PHONE_CONFIRMATION_MIN_SEATS, available, by_id, by_token, confirm,
    confirmed_ticket_link_key, describe, lock_inventory, now_ms, save,
)

router = APIRouter(tags=["reservations"])
admin = APIRouter(prefix="/admin/reservations", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/show")
async def get_show(session: SessionDep) -> Show:
    settings = get_settings()
    return Show(title=settings.play_title, theatre=settings.theatre, venue=settings.venue,
                date=settings.show_date, time=settings.show_time, capacity=settings.seat_capacity,
                available=await available(session, now_ms()), hold_minutes=HOLD_MINUTES,
                phone_confirmation_min_seats=PHONE_CONFIRMATION_MIN_SEATS)


@router.post("/reservations", status_code=201, response_model_exclude_none=True)
async def reserve(body: Booking, session: SessionDep, tasks: BackgroundTasks) -> Hold:
    row, phone_token = await save(session, body, tasks)
    settings = get_settings()
    return Hold(
        phone_ticket_token=phone_token,
        expires_at=row.expires_at,
        contact_email=settings.contact_email.strip(),
        contact_phone=settings.contact_phone.strip(),
    )


@router.post("/ticket", response_model_exclude_none=True)
async def get_ticket(body: TicketKey, session: SessionDep) -> GuestTicket:
    row = await by_token(session, body.token)
    ticket = describe(row, now_ms())
    phone = get_settings().contact_phone.strip() if row.seats >= PHONE_CONFIRMATION_MIN_SEATS else None
    return GuestTicket(**ticket.model_dump(exclude={"email", "created_at"}), contact_phone=phone)


@router.post("/ticket/confirm", response_model=Ticket)
async def confirm_ticket(body: TicketKey, session: SessionDep):
    now = await lock_inventory(session)
    row = await by_token(session, body.token)
    return await confirm(session, row, now, admin=False)


@admin.post("/{reservation_id}/confirm")
async def confirm_reservation(reservation_id: int, session: SessionDep) -> AdminReservation:
    now = await lock_inventory(session)
    row = await by_id(session, reservation_id)
    return await confirm(session, row, now, admin=True)


@admin.get("/{reservation_id}/ticket-link")
async def get_ticket_link(reservation_id: int, session: SessionDep) -> str:
    row = await by_id(session, reservation_id)
    if not row.confirmed:
        raise HTTPException(409, "Link do karte je dostupan tek nakon potvrde rezervacije.")
    return get_settings().ticket_url(confirmed_ticket_link_key(row))


@admin.get("")
async def list_reservations(session: SessionDep) -> list[AdminReservation]:
    rows = await session.scalars(select(Reservation).order_by(Reservation.id.desc()))
    now = now_ms()
    return [describe(row, now) for row in rows]


@admin.post("", status_code=201)
async def create_reservation(body: AdminBooking, session: SessionDep, tasks: BackgroundTasks) -> AdminReservation:
    row, _ = await save(session, body, tasks)
    return describe(row, now_ms())


@admin.put("/{reservation_id}")
async def edit_reservation(
    reservation_id: int, body: AdminBooking, session: SessionDep, tasks: BackgroundTasks,
) -> AdminReservation:
    row, _ = await save(session, body, tasks, reservation_id)
    return describe(row, now_ms())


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
