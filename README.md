# Single-performance box office

## Local setup

Use Python 3.14 and uv. Run these commands in the backend directory. Copy the example only on first setup and keep your own .env private.

```powershell
uv sync --locked
Copy-Item .env.example .env
uv run alembic upgrade head
uv run python -m app.admin
uv run uvicorn app.main:app --reload
```

If the virtual environment already exists, you can replace `uv run` with `.\.venv\Scripts\` before each executable. For example, run `.\.venv\Scripts\python -m app.admin` to create an administrator. The command prompts for a new username and password. There is no shared login or public registration endpoint. Accounts created by the original template remain non-admin.

Start the Vite app in the frontend directory with `npm ci` and `npm run dev`. Open [the reservation form](http://localhost:5173/) or [the admin panel](http://localhost:5173/admin). The [API explorer](http://127.0.0.1:8000/docs) runs on port 8000.

In local development, `MAIL_MODE=console` writes each email to `.outbox/ticket-001.html` or the corresponding ticket number and prints the file path. Open the file and click **Preuzmite kartu**. Confirm on the page, then reuse the same link to show or print the ticket. These local files contain names and private links. Keep the folder private and remove previews after testing.

## Configure a real performance

Edit the backend .env and restart the API. The title, date, time, theatre, venue and capacity in .env.example are samples. Set all of them before opening bookings. Date and time are venue-local display strings. The application does not automatically close bookings at showtime. Keep capacity consistent across workers and use one database per performance.

- Set `FRONTEND_URL` to the public HTTPS origin that serves the React app. Serve /ticket and /admin through the same index.html fallback. Proxy /api to FastAPI, stripping the /api prefix.
- Set `CONTACT_EMAIL` and `CONTACT_PHONE` to the guest support details shown after a successful booking. Blank fields are hidden. These settings are independent of the sending address.
- Set `MAIL_MODE=brevo`, `SENDER_EMAIL` to a verified sender and `BREVO_API_KEY` to a private [Brevo transactional email API](https://developers.brevo.com/reference/send-transac-email) key. Check the account's sending allowance and test delivery to a mailbox you control. A provider rejection releases a new hold. A successful API response only indicates acceptance for delivery.
- Use a stable private `JWT_SECRET` for all workers, for example the output of `python -c "import secrets; print(secrets.token_hex(32))"`. Without one, restarting the server invalidates logins. Keep API keys and the signing secret out of Vite variables.
- Use a persistent SQLite file on a single host or a shared PostgreSQL database with a postgresql+asyncpg URL. Run migrations before starting the server. Use HTTPS and configure rate limiting at the reverse proxy for /api/reservations and /api/auth/login to protect availability and email quota. No per-guest seat cap is imposed beyond availability.

## Reservation rules

Writes serialize against the single performance row. The available count subtracts confirmed seats and unexpired holds. Seats return automatically when the 15-minute deadline passes. Expired rows stay visible for reporting. The server checks the deadline at confirmation even if the browser has an old page. Ticket numbers are sequential and displayed as #001, #002 and so on. Only a random private link can access a ticket. Its token travels in the URL fragment and API request body. The database stores its hash.

Admins can create confirmed tickets or pending holds. Changing the email address sends a new link and invalidates the old one. Renewing an expired hold or returning a confirmed ticket to pending also sends a fresh link. Ordinary edits preserve the link. Deleting a row invalidates its ticket. CSV export includes all statuses, including expired rows. Filter to confirmed rows for a door list.

## Verification

```powershell
uv run python -m unittest -v
uv run alembic check
```

The tests use temporary SQLite databases and never contact Brevo. Regenerate the frontend API with `npm run gen:api` after changing the schema.
