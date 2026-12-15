from sqlalchemy import BigInteger, CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Performance(Base):
    """Singleton locked before any changes to this show's inventory."""
    __tablename__ = "performance"

    id: Mapped[int] = mapped_column(primary_key=True)


class Reservation(Base):
    __tablename__ = "reservations"
    __table_args__ = (CheckConstraint("seats > 0"), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(254))
    seats: Mapped[int]
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # UTC epoch milliseconds keep the expiry boundary identical on SQLite and Postgres.
    created_at: Mapped[int] = mapped_column(BigInteger)
    expires_at: Mapped[int] = mapped_column(BigInteger)
    confirmed: Mapped[bool]
