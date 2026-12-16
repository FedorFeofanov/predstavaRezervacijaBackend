import asyncio
import csv
import contextlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.database import get_session
from app.main import app
from app.models import Base, Performance, User
from app.security import create_access_token
from app.services.mail import send_ticket

guest = {"name": "Alex Example", "email": "alex@example.com", "seats": 2}
admin = "/admin/reservations"


class Reservations(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = Path(tmp.name, "test.db").as_posix()
        engine = create_async_engine(f"sqlite+aiosqlite:///{db}")
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)

        async def override():
            async with sessions() as session:
                yield session

        self.enterContext(patch.dict(app.dependency_overrides, {get_session: override}))
        self.enterContext(patch.object(get_settings(), "seat_capacity", 3))
        self.send = self.enterContext(patch("app.services.reservations.send_ticket", new_callable=AsyncMock))
        self.time = self.enterContext(patch("app.services.reservations.now_ms", return_value=1000000))
        self.enterContext(patch("app.handlers.reservations.now_ms", self.time))
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"))
        async with sessions() as session:
            staff = User(nickname="staff", password_hash="unused", is_admin=True)
            visitor = User(nickname="visitor", password_hash="unused")
            session.add_all([Performance(id=1), staff, visitor])
            await session.commit()
            self.auth = {"Authorization": "Bearer " + create_access_token(staff.id)}
            self.visitor = {"Authorization": "Bearer " + create_access_token(visitor.id)}

    async def available(self):
        return (await self.client.get("/show")).json()["available"]

    async def hold(self):
        result = await self.client.post("/reservations", json=guest)
        self.assertEqual(result.status_code, 201, result.text)
        self.assertEqual(result.json()["expires_at"], 1900000)
        self.assertEqual(set(result.json()), {"expires_at", "contact_email", "contact_phone"})
        return {"token": self.send.await_args.args[1]}

    async def test_reservation_contacts(self):
        with (patch.object(get_settings(), "contact_email", " blagajna@example.com "),
              patch.object(get_settings(), "contact_phone", "+381 21 123 456")):
            result = await self.client.post("/reservations", json=guest)
            self.assertEqual(result.json()["contact_email"], "blagajna@example.com")
            self.assertEqual(result.json()["contact_phone"], "+381 21 123 456")
            key = {"token": self.send.await_args.args[1]}
            ticket = (await self.client.post("/ticket", json=key)).json()
            self.assertNotIn("contact_email", ticket)
            self.assertNotIn("contact_phone", ticket)

    async def test_confirm_and_reopen(self):
        key = await self.hold()
        self.assertEqual(await self.available(), 1)
        ticket = (await self.client.post("/ticket", json=key)).json()
        self.assertEqual(ticket["status"], "pending")
        self.assertNotIn("email", ticket)
        self.assertEqual(ticket["name"], guest["name"])
        self.assertEqual(ticket["seats"], 2)
        self.assertEqual((await self.client.post("/ticket/confirm", json=key)).status_code, 200)
        self.time.return_value += 999999
        for path in ["/ticket", "/ticket/confirm"]:
            self.assertEqual((await self.client.post(path, json=key)).json()["status"], "confirmed")
        self.assertEqual(await self.available(), 1)

    async def test_expiry_boundary(self):
        key = await self.hold()
        self.time.return_value += 899999
        self.assertEqual(await self.available(), 1)
        self.time.return_value += 1
        self.assertEqual(await self.available(), 3)
        self.assertEqual((await self.client.post("/ticket/confirm", json=key)).status_code, 410)
        self.assertEqual((await self.client.post("/ticket", json=key)).json()["status"], "expired")
        self.assertEqual((await self.client.post("/reservations", json=guest)).status_code, 201)

    async def test_concurrent_requests(self):
        results = await asyncio.gather(*(self.client.post("/reservations", json=guest) for _ in range(5)))
        self.assertEqual(sorted(r.status_code for r in results), [201, 409, 409, 409, 409])
        self.send.assert_awaited_once()
        self.assertEqual(await self.available(), 1)

    async def test_brevo_failure_releases_seats(self):
        with (patch("app.services.reservations.send_ticket", send_ticket),
              patch.object(get_settings(), "mail_mode", "brevo"),
              patch.object(get_settings(), "brevo_api_key", "test"),
              patch.object(get_settings(), "sender_email", "theatre@example.com"),
              patch("app.services.mail.httpx.AsyncClient") as client):
            post = client.return_value.__aenter__.return_value.post
            post.side_effect = httpx.ConnectError("offline")
            result = await self.client.post("/reservations", json=guest)
            self.assertEqual(result.status_code, 503)
            self.assertIn("Preuzmite kartu", post.await_args.kwargs["json"]["htmlContent"])
            self.assertEqual(await self.available(), 3)

    async def test_local_email_preview(self):
        with (patch("app.services.reservations.send_ticket", send_ticket),
              patch.object(get_settings(), "mail_mode", "console"),
              tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp)):
            result = await self.client.post("/reservations", json={**guest, "name": "<Guest>"})
            self.assertEqual(result.status_code, 201)
            preview = Path(".outbox/ticket-001.html").read_text(encoding="utf-8")
            self.assertIn("&lt;Guest&gt;", preview)
            self.assertIn("Preuzmite kartu", preview)
            token = preview.split("/ticket#")[1].split('"')[0]
            result = await self.client.post("/ticket/confirm", json={"token": token})
            self.assertEqual(result.json()["status"], "confirmed")

    async def test_admin_access_and_crud(self):
        for headers in [{}, self.visitor]:
            for path in [admin, admin + "/export"]:
                self.assertEqual((await self.client.get(path, headers=headers)).status_code, 401)
        body = {**guest, "confirmed": True, "name": "=Example"}
        result = await self.client.post(admin, json=body, headers=self.auth)
        self.assertEqual(result.status_code, 201)
        url = f"{admin}/{result.json()['id']}"
        key = {"token": self.send.await_args.args[1]}
        self.assertEqual((await self.client.get(admin, headers=self.auth)).json(), [result.json()])
        for seats, expected in [(4, 409), (3, 200)]:
            edit = await self.client.put(url, json={**body, "seats": seats}, headers=self.auth)
            self.assertEqual(edit.status_code, expected)
        self.assertEqual(await self.available(), 0)
        export = await self.client.get(admin + "/export", headers=self.auth)
        self.assertEqual(list(csv.reader(export.text.splitlines()))[1][:5],
                         ["#001", "'=Example", guest["email"], "3", "Potvrđena"])
        await self.client.put(url, json={**body, "email": "new@example.com"}, headers=self.auth)
        self.assertEqual((await self.client.post("/ticket", json=key)).status_code, 404)
        self.assertEqual((await self.client.delete(url, headers=self.auth)).status_code, 204)
        self.assertEqual(await self.available(), 3)

    async def test_bad_submissions(self):
        for bad in [{"name": " "}, {"seats": 0}, {"seats": 1.2}, {"email": "invalid"}, {"confirmed": True}]:
            result = await self.client.post("/reservations", json={**guest, **bad})
            self.assertEqual(result.status_code, 422)
        self.send.assert_not_called()
        self.assertEqual(await self.available(), 3)

