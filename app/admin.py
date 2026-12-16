"""Run python -m app.admin to create a local box office account."""
import asyncio
from getpass import getpass

from app.database import SessionFactory, engine
from app.repositories import UserRepository
from app.security import hash_password


async def create_admin():
    name = input("New admin username: ").strip()
    password = getpass("New password: ")
    if not 3 <= len(name) <= 50 or len(password) < 10 or len(password.encode()) > 72:
        raise SystemExit("Use a 3–50 character username and at least 12 password characters (max 72 bytes).")
    if password != getpass("Repeat password: "):
        raise SystemExit("Passwords do not match.")
    async with SessionFactory() as session:
        users = UserRepository(session)
        if await users.get_by_nickname(name):
            raise SystemExit("Username already exists.")
        user = await users.create(name, await hash_password(password))
        user.is_admin = True
        await session.commit()
    await engine.dispose()
    print("Admin created.")


if __name__ == "__main__":
    asyncio.run(create_admin())
