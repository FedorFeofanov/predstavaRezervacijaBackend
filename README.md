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

In local development, `MAIL_MODE=console` writes each guest email to `.outbox/ticket-001.html` or the corresponding ticket number and prints the file path. Open the file and click **Preuzmite kartu**. Confirm on the page, then use **Sačuvaj kartu** to download a PDF. The same email link reopens the current ticket. These local files contain names and private links. Keep the folder private and remove previews after testing.

## Configure a real performance

Edit the backend .env and restart the API. The title, date, time, theatre, venue and capacity in .env.example are samples. Set all of them before opening bookings. Date and time are venue-local display strings. The application does not automatically close bookings at showtime. Keep capacity consistent across workers and use one database per performance.

- Set `FRONTEND_URL` to the public HTTPS origin that serves the React app. Serve /ticket and /admin through the same index.html fallback. Proxy /api to FastAPI, stripping the /api prefix.
- Set `CONTACT_EMAIL` and `CONTACT_PHONE` to the guest support details shown after a successful booking. Set `CONTACT_PHONE` before opening group bookings. If blank, the group page asks guests to contact the organizer without showing a phone link. These settings are independent of the sending address.
- Set `MAIL_MODE=resend` and `RESEND_API_KEY` to a private [Resend API key](https://resend.com/api-keys) with sending permission. Set `SENDER_EMAIL` to a plain address on a [domain verified in Resend](https://resend.com/docs/dashboard/domains/introduction). The backend adds the theatre name when configured. Keep the key on the server and restart the API after changing settings.
- Guest confirmations, tickets and sold-out alerts all use the [Resend email API](https://resend.com/docs/api-reference/emails/send-email). Test delivery to a mailbox you control. A successful request means Resend accepted the message for delivery. An absent key or sender, a failed request or a provider rejection returns an error for guest emails and releases a new hold.
- Use a stable private `JWT_SECRET` for all workers, for example the output of `python -c "import secrets; print(secrets.token_hex(32))"`. Without one, restarting the server invalidates logins and signed links sent on admin confirmation. Keep API keys and the signing secret out of Vite variables.
- Use a persistent SQLite file on a single host or a shared PostgreSQL database with a postgresql+asyncpg URL. Run migrations before starting the server. Use HTTPS and configure rate limiting at the reverse proxy for /api/reservations and /api/auth/login to protect availability and email quota. No per-guest seat cap is imposed beyond availability.

## Reservation rules

Writes serialize against the single performance row. The available count subtracts confirmed seats and unexpired holds. Seats return automatically when the 15-minute deadline passes. Expired rows stay visible for reporting. The server checks the deadline at confirmation even if the browser has an old page. Ticket numbers are sequential and displayed as #001, #002 and so on. Ticket access requires a private link. The random token travels in the URL fragment and API request body. The database stores its hash.

When availability reaches zero, the homepage shows **Sva mesta su zauzeta**. It checks availability every 15 seconds and restores the form if seats reopen. Each time a booking or admin edit takes the last available seat, the organizer receives an **All seats reserved** email at `CONTACT_EMAIL`. Active holds count toward this alert. Confirming them does not repeat it. Leave the address blank to disable the alert. Console mode saves the latest alert to `.outbox/sold-out.html`. A delivery failure is logged and leaves the reservation intact.

Guests booking 1–19 seats receive an email link for self-confirmation. For 20 or more seats the initial hold sends no email to the guest. The guest sees the deadline, reservation number and phone instructions. The private page refreshes every five seconds while pending. Guests cannot confirm these groups through the public API.

In the admin table, find the pending reservation by number, verify the guest's details and choose **Potvrdite** followed by **Potvrdite i pošaljite kartu**. Admin confirmation sends a signed link to the ticket and keeps the original guest page valid. If the mail service rejects the message the hold stays pending and can be retried before expiry. An expired reservation must be booked again or renewed as a pending hold.

Use the link icon beside a confirmed reservation to copy its private ticket URL without sending another email. If clipboard access is blocked, a dialog shows the link for manual copying. Anyone with the link can view and download that ticket. Copied links use the same stable `JWT_SECRET` as admin confirmation emails.

Creating an already confirmed reservation also sends its ticket. Updating the email address invalidates the previous links. Pending groups still require a call. Deleting a row invalidates its ticket. CSV export includes all statuses, including expired rows. Filter to confirmed rows for a door list.

## Verification

```powershell
uv run python -m unittest -v
uv run alembic check
```

The tests use temporary SQLite databases and mock Resend's HTTP transport. Regenerate the frontend API with `npm run gen:api` after changing the schema.
