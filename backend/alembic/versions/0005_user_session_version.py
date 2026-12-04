"""Add users.session_version so a password reset can revoke every existing session."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "0005_user_session_version"
down_revision = "0004_password_reset_tokens"
branch_labels = None
depends_on = None
SCHEMA = "flowforge"


def _has_column() -> bool:
    return any(c["name"] == "session_version" for c in inspect(op.get_bind()).get_columns("users", schema=SCHEMA))


def upgrade():
    if not _has_column():
        op.add_column("users", sa.Column("session_version", sa.Integer, nullable=False, server_default="0"), schema=SCHEMA)


def downgrade():
    if _has_column():
        op.drop_column("users", "session_version", schema=SCHEMA)
