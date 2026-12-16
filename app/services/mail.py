import logging
from html import escape
from pathlib import Path

import httpx
from fastapi import HTTPException

from app.config import get_settings
from app.models import Reservation


async def send_ticket(row: Reservation, token: str, minutes: int) -> None:
    settings = get_settings()
    link = settings.ticket_url(token)
    seats = f"Broj mesta: {row.seats}"
    instructions = ("Vaša rezervacija je potvrđena." if row.confirmed else
                    f"Otvorite link i potvrdite rezervaciju u roku od {minutes} minuta da biste zadržali mesta.")
    title = settings.play_title
    details = f"{title} · {settings.show_date} · {settings.show_time} · {settings.venue}"
    await _deliver(
        recipient=row.email,
        preview_name=f"ticket-{row.id:03d}.html",
        subject=f"{title} — {'Vaša karta' if row.confirmed else 'Potvrdite rezervaciju'}",
        text=f"Ime i prezime: {row.name}\n{details}\n{seats} · #{row.id:03d}\n{instructions}\nPreuzmite kartu: {link}",
        html=f"""<html lang="sr-Latn"><head><meta charset="utf-8"></head><body style="color:#142e25;font:16px Arial,sans-serif">
        <h1>{escape(title)}</h1><p>Ime i prezime: {escape(row.name)}</p>
        <p>{escape(details)}<br>{seats} · #{row.id:03d}</p>
        <p>{instructions}</p><p><a href="{escape(link)}"
        style="display:inline-block;background:#0e4031;color:white;padding:15px 22px;border-radius:5px;text-decoration:none">Preuzmite kartu</a></p>
        <p>Sačuvajte ovaj imejl da biste ponovo otvorili kartu.</p></body></html>""",
    )


async def send_sold_out() -> None:
    settings = get_settings()
    recipient = settings.contact_email.strip()
    if not recipient:
        return
    details = f"{settings.play_title} · {settings.show_date} · {settings.show_time} · {settings.venue}"
    try:
        await _deliver(
            recipient=recipient,
            preview_name="sold-out.html",
            subject="All seats reserved",
            text=f"Sva mesta su rezervisana.\n{details}",
            html=f'<html lang="sr-Latn"><body><h1>Sva mesta su rezervisana.</h1><p>{escape(details)}</p></body></html>',
        )
    except HTTPException:
        logging.getLogger(__name__).exception("Could not send the sold-out notification")


async def _deliver(*, recipient: str, preview_name: str, subject: str, text: str, html: str) -> None:
    settings = get_settings()
    if settings.mail_mode == "console":
        preview = Path(".outbox") / preview_name
        try:
            preview.parent.mkdir(exist_ok=True)
            preview.write_text(html, encoding="utf-8")
        except OSError:
            raise HTTPException(503, "Nije moguće sačuvati lokalni pregled imejla.") from None
        print(f"Development email saved to {preview.resolve()}", flush=True)
        return

    api_key = settings.resend_api_key.strip()
    sender = settings.sender_email.strip()
    if not api_key or not sender:
        raise HTTPException(503, "Slanje imejlova nije podešeno. Obratite se organizatoru.")

    name = settings.theatre.strip()
    message = {
        "from": f"{name} <{sender}>" if name else sender,
        "to": [recipient],
        "subject": subject,
        "text": text,
        "html": html,
    }
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            result = await client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {api_key}", "User-Agent": "theatre-box-office/1.0"},
                json=message,
            )
            result.raise_for_status()
    except httpx.HTTPError as exc:
        # Keep recipient details, ticket links and credentials out of the logs.
        reason = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else type(exc).__name__
        logging.getLogger(__name__).warning("Resend delivery failed (%s)", reason)
        raise HTTPException(503, "Slanje imejla nije uspelo. Pokušajte ponovo kasnije.") from None
