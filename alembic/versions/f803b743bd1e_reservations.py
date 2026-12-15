"""Add the single performance, reservations and explicit admin role."""
from alembic import op
import sqlalchemy as sa

revision = "f803b743bd1e"
down_revision = "acd237d01cb5"


def upgrade() -> None:
    op.add_column("users", sa.Column("is_admin", sa.Boolean(), server_default=sa.false(), nullable=False))
    show = op.create_table("performance", sa.Column("id", sa.Integer, primary_key=True))
    op.bulk_insert(show, [{"id": 1}])
    op.create_table(
        "reservations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("seats", sa.Integer, nullable=False),
        sa.Column("token_hash", sa.String(64), unique=True, nullable=False),
        sa.Column("created_at", sa.BigInteger, nullable=False),
        sa.Column("expires_at", sa.BigInteger, nullable=False),
        sa.Column("confirmed", sa.Boolean, nullable=False),
        sa.CheckConstraint("seats > 0"),
        sqlite_autoincrement=True,
    )


def downgrade() -> None:
    op.drop_table("reservations")
    op.drop_table("performance")
    op.drop_column("users", "is_admin")
