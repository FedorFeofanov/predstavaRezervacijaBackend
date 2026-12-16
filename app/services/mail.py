from html import escape
from pathlib import Path

import httpx
from fastapi import HTTPException

from app.config import get_settings
from app.models import Reservation


async def send_ticket(row: Reservation, token: str, minutes: int) -> None:
    settings = get_settings()
    link = f"{str(settings.frontend_url).rstrip('/')}/ticket#{token}"
    seats = f"Broj mesta: {row.seats}"
    instructions = ("Vaša rezervacija je potvrđena." if row.confirmed else
                    f"Otvorite link i potvrdite rezervaciju u roku od {minutes} minuta da biste zadržali mesta.")
    title = settings.play_title
    details = f"{title} · {settings.show_date} · {settings.show_time} · {settings.venue}"
    message = {
        "sender": {"email": settings.sender_email, "name": settings.theatre},
        "to": [{"email": row.email}],
        "subject": f"{title} — {'Vaša karta' if row.confirmed else 'Potvrdite rezervaciju'}",
        "textContent": f"Ime i prezime: {row.name}\n{details}\n{seats} · #{row.id:03d}\n{instructions}\nPreuzmite kartu: {link}",
        "htmlContent": f"""<html lang="sr-Latn"><head><meta charset="utf-8"></head><body style="color:#142e25;font:16px Arial,sans-serif">
        <h1>{escape(title)}</h1><p>Ime i prezime: {escape(row.name)}</p>
        <p>{escape(details)}<br>{seats} · #{row.id:03d}</p>
        <p>{instructions}</p><p><a href="{escape(link)}"
        style="display:inline-block;background:#0e4031;color:white;padding:15px 22px;border-radius:5px;text-decoration:none">Preuzmite kartu</a></p>
        <p>Sačuvajte ovaj imejl da biste ponovo otvorili kartu.</p></body></html>""",
    }
    if settings.mail_mode == "console":
        preview = Path(".outbox") / f"ticket-{row.id:03d}.html"
        try:
            preview.parent.mkdir(exist_ok=True)
            preview.write_text(message["htmlContent"], encoding="utf-8")
        except OSError:
            raise HTTPException(503, "Nije moguće sačuvati lokalni pregled imejla.") from None
        print(f"Development email saved to {preview.resolve()}", flush=True)
        return

    if not settings.brevo_api_key or not settings.sender_email:
        raise HTTPException(503, "Slanje imejlova nije podešeno. Obratite se organizatoru.")

    try:
        async with httpx.AsyncClient(timeout=8) as client:
            result = await client.post("https://api.brevo.com/v3/smtp/email",
                                       headers={"api-key": settings.brevo_api_key}, json=message)
            result.raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(503, "Slanje imejla nije uspelo. Pokušajte ponovo kasnije.") from None
