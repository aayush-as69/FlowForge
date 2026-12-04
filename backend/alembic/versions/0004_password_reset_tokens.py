"""Add one-time password reset tokens."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "0004_password_reset_tokens"
down_revision = "0003_workflow_definitions"
branch_labels = None
depends_on = None
SCHEMA = "flowforge"


def upgrade():
    if "password_reset_tokens" in inspect(op.get_bind()).get_table_names(schema=SCHEMA):
        return
    op.create_table(
        "password_reset_tokens",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey(f"{SCHEMA}.users.id"), nullable=False, index=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        schema=SCHEMA,
    )


def downgrade():
    if "password_reset_tokens" in inspect(op.get_bind()).get_table_names(schema=SCHEMA):
        op.drop_table("password_reset_tokens", schema=SCHEMA)
