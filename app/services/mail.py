from html import escape
from pathlib import Path

import httpx
from fastapi import HTTPException

from app.config import get_settings
from app.models import Reservation


async def send_ticket(row: Reservation, token: str, minutes: int) -> None:
    settings = get_settings()
    link = f"{str(settings.frontend_url).rstrip('/')}/ticket#{token}"
    seats = f"{row.seats} seat{'s' if row.seats != 1 else ''}"
    instructions = ("Your reservation is confirmed." if row.confirmed else
                    f"Open your ticket and confirm within {minutes} minutes to keep your seats.")
    title = settings.play_title
    details = f"{title} · {settings.show_date} · {settings.show_time} · {settings.venue}"
    html_content = f"""<html><head><meta charset="utf-8"></head><body style="color:#142e25;font:16px Arial,sans-serif">
        <h1>{escape(title)}</h1><p>Hello {escape(row.name)},</p>
        <p>{escape(details)}<br>{seats} · #{row.id:03d}</p>
        <p>{instructions}</p><p><a href="{escape(link)}"
        style="display:inline-block;background:#0e4031;color:white;padding:15px 22px;border-radius:5px;text-decoration:none">Get your ticket</a></p>
        <p>Keep this email to reopen your ticket.</p></body></html>"""
    message = {
        "sender": {"email": settings.sender_email, "name": settings.theatre},
        "to": [{"email": row.email}],
        "subject": f"{title} — {'Your ticket' if row.confirmed else 'Confirm your reservation'}",
        "textContent": f"Hello {row.name}, {details} ({seats}). {instructions} Get your ticket: {link}",
        "htmlContent": html_content,
    }
    if settings.mail_mode == "console":
        preview = Path(".outbox") / f"ticket-{row.id:03d}.html"
        try:
            preview.parent.mkdir(exist_ok=True)
            preview.write_text(html_content, encoding="utf-8")
        except OSError:
            raise HTTPException(503, "Could not save the local email preview.") from None
        print(f"Development email saved to {preview.resolve()}", flush=True)
        return

    if not settings.brevo_api_key or not settings.sender_email:
        raise HTTPException(503, "Email delivery is not configured. Please contact the theatre.")

    try:
        async with httpx.AsyncClient(timeout=8) as client:
            result = await client.post("https://api.brevo.com/v3/smtp/email",
                                       headers={"api-key": settings.brevo_api_key}, json=message)
            result.raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(503, "Could not send the email. Please try again later.") from None
