import asyncio
import csv
import contextlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import HTTPException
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
        self.enterContext(patch.object(get_settings(), "contact_email", ""))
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

    async def test_phone_threshold_and_admin_ticket(self):
        with (patch.object(get_settings(), "seat_capacity", 50),
              patch.object(get_settings(), "contact_phone", "+381 21 123 456")):
            show = (await self.client.get("/show")).json()
            self.assertEqual(show["phone_confirmation_min_seats"], 20)
            small = await self.client.post("/reservations", json={**guest, "seats": 19})
            self.assertEqual(small.status_code, 201)
            self.assertNotIn("phone_ticket_token", small.json())
            self.send.assert_awaited_once()
            self.send.reset_mock()

            hold = await self.client.post("/reservations", json={**guest, "seats": 20})
            key = {"token": hold.json()["phone_ticket_token"]}
            self.assertEqual(await self.available(), 11)
            ticket = (await self.client.post("/ticket", json=key)).json()
            self.assertEqual(ticket["contact_phone"], "+381 21 123 456")
            self.assertEqual(ticket["status"], "pending")
            self.assertEqual((await self.client.post("/ticket/confirm", json=key)).status_code, 403)
            path = f"{admin}/{ticket['id']}/confirm"
            for headers in [{}, self.visitor]:
                self.assertEqual((await self.client.post(path, headers=headers)).status_code, 401)
            self.send.assert_not_awaited()

            responses = await asyncio.gather(*(self.client.post(path, headers=self.auth) for _ in range(2)))
            self.assertTrue(all(r.json()["status"] == "confirmed" for r in responses))
            self.send.assert_awaited_once()
            row, sent, _ = self.send.await_args.args
            self.assertEqual(row.email, guest["email"])
            self.assertTrue(row.confirmed)
            self.time.return_value += 900000
            self.assertEqual(await self.available(), 30)
            for link in [key, {"token": sent}]:
                result = (await self.client.post("/ticket", json=link)).json()
                self.assertEqual(result["status"], "confirmed")
                self.assertEqual(result["seats"], 20)
                self.assertNotIn("email", result)
            tampered = {"token": sent[:-1] + ("B" if sent[-1] == "A" else "A")}
            self.assertEqual((await self.client.post("/ticket", json=tampered)).status_code, 404)
            await self.client.delete(f"{admin}/{ticket['id']}", headers=self.auth)
            self.assertEqual((await self.client.post("/ticket", json={"token": sent})).status_code, 404)

    async def test_expired_phone_hold(self):
        with patch.object(get_settings(), "seat_capacity", 25):
            hold = await self.client.post("/reservations", json={**guest, "seats": 21})
            self.assertEqual(hold.status_code, 201)
            self.assertEqual(await self.available(), 4)
            self.time.return_value += 900000
            self.assertEqual(await self.available(), 25)
            result = await self.client.post(f"{admin}/1/confirm", headers=self.auth)
            self.assertEqual(result.status_code, 410)
            self.send.assert_not_awaited()

    async def test_admin_retry_and_edit_confirmation(self):
        key = await self.hold()
        self.send.reset_mock()
        self.send.side_effect = HTTPException(503, "offline")
        failure = await self.client.post(f"{admin}/1/confirm", headers=self.auth)
        self.assertEqual(failure.status_code, 503)
        self.assertEqual((await self.client.post("/ticket", json=key)).json()["status"], "pending")
        self.send.reset_mock(side_effect=True)
        for _ in range(2):
            result = await self.client.put(f"{admin}/1", headers=self.auth, json={**guest, "confirmed": True})
            self.assertEqual(result.json()["status"], "confirmed")
        self.send.assert_awaited_once()
        link = {"token": self.send.await_args.args[1]}
        self.assertEqual((await self.client.post("/ticket", json=link)).json()["status"], "confirmed")
        self.assertEqual((await self.client.post("/ticket", json=key)).json()["status"], "confirmed")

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

    async def test_admin_copy_ticket_link(self):
        key = await self.hold()
        path = f"{admin}/1/ticket-link"
        self.assertEqual((await self.client.get(path, headers=self.auth)).status_code, 409)
        await self.client.post("/ticket/confirm", json=key)
        for headers in [{}, self.visitor]:
            self.assertEqual((await self.client.get(path, headers=headers)).status_code, 401)
        response = await self.client.get(path, headers=self.auth)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        url, token = response.json().split("#")
        self.assertEqual(url, str(get_settings().frontend_url).rstrip("/") + "/ticket")
        copied = {"token": token}
        for link in [key, copied]:
            result = (await self.client.post("/ticket", json=link)).json()
            self.assertEqual(result["status"], "confirmed")
            self.assertEqual(result["id"], 1)
        self.send.assert_awaited_once()
        await self.client.delete(f"{admin}/1", headers=self.auth)
        self.assertEqual((await self.client.get(path, headers=self.auth)).status_code, 404)
        self.assertEqual((await self.client.post("/ticket", json=copied)).status_code, 404)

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

    async def test_sold_out_once_per_transition(self):
        with (patch.object(get_settings(), "contact_email", " office@example.com "),
              patch("app.services.mail._deliver") as deliver):
            await self.hold()
            deliver.assert_not_awaited()
            last = {**guest, "seats": 1}
            responses = await asyncio.gather(*(self.client.post("/reservations", json=last) for _ in range(3)))
            self.assertEqual(sorted(r.status_code for r in responses), [201, 409, 409])
            key = {"token": self.send.await_args.args[1]}
            self.assertEqual(await self.available(), 0)
            self.assertEqual((await self.client.post("/ticket/confirm", json=key)).status_code, 200)
            deliver.assert_awaited_once()
            self.assertEqual(deliver.await_args.kwargs["recipient"], "office@example.com")
            self.assertEqual(deliver.await_args.kwargs["subject"], "All seats reserved")
            self.time.return_value += 900000
            self.assertEqual(await self.available(), 2)
            result = await self.client.post("/reservations", json=guest)
            self.assertEqual(result.status_code, 201)
            self.assertEqual(deliver.await_count, 2)

    async def test_sold_out_phone_and_admin(self):
        with (patch.object(get_settings(), "seat_capacity", 20),
              patch.object(get_settings(), "contact_email", "office@example.com"),
              patch("app.services.mail._deliver") as deliver):
            group = {**guest, "seats": 20}
            result = await self.client.post("/reservations", json=group)
            self.assertIn("phone_ticket_token", result.json())
            self.send.assert_not_awaited()
            deliver.assert_awaited_once()
            path = f"{admin}/1"
            await self.client.post(path + "/confirm", headers=self.auth)
            self.send.assert_awaited_once()
            for seats, alerts in [(20, 1), (19, 1), (20, 2)]:
                edit = {**group, "confirmed": True, "seats": seats}
                response = await self.client.put(path, json=edit, headers=self.auth)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(deliver.await_count, alerts)
            await self.client.delete(path, headers=self.auth)
            await self.client.post(admin, json={**group, "confirmed": True}, headers=self.auth)
            self.assertEqual(deliver.await_count, 3)

    async def test_sold_out_delivery_failures(self):
        with (patch.object(get_settings(), "contact_email", "office@example.com"),
              patch("app.services.mail._deliver", side_effect=HTTPException(503, "offline")) as deliver):
            last = {**guest, "seats": 3}
            self.send.side_effect = HTTPException(503, "offline")
            self.assertEqual((await self.client.post("/reservations", json=last)).status_code, 503)
            deliver.assert_not_awaited()
            self.assertEqual(await self.available(), 3)
            self.send.reset_mock(side_effect=True)
            with self.assertLogs("app.services.mail", level="ERROR"):
                self.assertEqual((await self.client.post("/reservations", json=last)).status_code, 201)
            self.assertEqual(await self.available(), 0)
            deliver.assert_awaited_once()

    def mock_resend(self):
        self.enterContext(patch("app.services.reservations.send_ticket", send_ticket))
        self.enterContext(patch.multiple(
            get_settings(), mail_mode="resend", resend_api_key="re_test",
            sender_email="tickets@example.com", theatre="Gimnazija Smart",
        ))
        # Keep HTTPX request serialization and status handling, replacing only the network.
        handler = AsyncMock(side_effect=lambda request: httpx.Response(200, json={"id": "email-id"}))
        self.enterContext(patch.object(httpx.AsyncHTTPTransport, "handle_async_request", handler))
        return handler

    async def test_resend_guest_and_admin_tickets(self):
        transport = self.mock_resend()
        result = await self.client.post("/reservations", json=guest)
        self.assertEqual(result.status_code, 201)
        transport.assert_awaited_once()
        request = transport.await_args.args[0]
        self.assertEqual(request.method, "POST")
        self.assertEqual(str(request.url), "https://api.resend.com/emails")
        self.assertEqual(request.headers["Authorization"], "Bearer re_test")
        self.assertEqual(request.headers["Content-Type"], "application/json")
        self.assertTrue(request.headers["User-Agent"])
        message = json.loads(request.content)
        self.assertEqual(set(message), {"from", "to", "subject", "html", "text"})
        self.assertEqual(message["from"], "Gimnazija Smart <tickets@example.com>")
        self.assertEqual(message["to"], [guest["email"]])
        self.assertIn("Potvrdite rezervaciju", message["subject"])
        self.assertIn("Preuzmite kartu", message["html"])
        self.assertIn("15 minuta", message["text"])
        token = message["html"].split("/ticket#")[1].split('"')[0]
        self.assertIn(get_settings().ticket_url(token), message["text"])
        ticket = await self.client.post("/ticket", json={"token": token})
        self.assertEqual(ticket.json()["status"], "pending")

        result = await self.client.post(f"{admin}/1/confirm", headers=self.auth)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(transport.await_count, 2)
        confirmed = json.loads(transport.await_args.args[0].content)
        self.assertIn("Vaša karta", confirmed["subject"])
        self.assertEqual(confirmed["to"], [guest["email"]])
        key = confirmed["html"].split("/ticket#")[1].split('"')[0]
        ticket = await self.client.post("/ticket", json={"token": key})
        self.assertEqual(ticket.json()["status"], "confirmed")

    async def test_resend_group_hold_only_notifies_organizer_when_full(self):
        transport = self.mock_resend()
        with patch.multiple(get_settings(), seat_capacity=20, contact_email="office@example.com", theatre=""):
            result = await self.client.post("/reservations", json={**guest, "seats": 20})
            self.assertEqual(result.status_code, 201)
            transport.assert_awaited_once()
            alert = json.loads(transport.await_args.args[0].content)
            self.assertEqual(alert["from"], "tickets@example.com")
            self.assertEqual(alert["to"], ["office@example.com"])
            self.assertEqual(alert["subject"], "All seats reserved")
            self.assertNotIn("/ticket#", alert["html"])
            self.assertNotIn(guest["email"], alert["text"])

    async def test_resend_failure_releases_seats(self):
        transport = self.mock_resend()
        transport.side_effect = [httpx.ConnectError("offline"), httpx.Response(403), httpx.Response(429)]
        for _ in range(3):
            with self.assertLogs("app.services.mail", level="WARNING"):
                result = await self.client.post("/reservations", json=guest)
            self.assertEqual(result.status_code, 503)
            self.assertEqual(await self.available(), 3)

    async def test_missing_resend_configuration(self):
        transport = self.mock_resend()
        for field in ["resend_api_key", "sender_email"]:
            with patch.object(get_settings(), field, " "):
                result = await self.client.post("/reservations", json=guest)
                self.assertEqual(result.status_code, 503)
                self.assertEqual(await self.available(), 3)
        transport.assert_not_awaited()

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

