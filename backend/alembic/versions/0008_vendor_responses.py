"""Record what vendors and receivers actually say: who confirmed an order and how, goods receipts and vendor invoices."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "0008_vendor_responses"
down_revision = "0007_native_systems"
branch_labels = None
depends_on = None
SCHEMA = "flowforge"

NEW_COLUMNS = (
    ("status", sa.String(20), "confirmed"),
    ("source", sa.String(20), "generated"),  # rows written before this revision were produced by FlowForge, not by a vendor
    ("note", sa.Text, None),
    ("recorded_by", sa.String(200), None),
)


def _tables() -> set[str]:
    return set(inspect(op.get_bind()).get_table_names(schema=SCHEMA))


def _columns() -> set[str]:
    return {c["name"] for c in inspect(op.get_bind()).get_columns("vendor_confirmations", schema=SCHEMA)}


def upgrade():
    have = _columns()
    for name, type_, default in NEW_COLUMNS:
        if name not in have:
            op.add_column("vendor_confirmations", sa.Column(name, type_, nullable=default is None, server_default=default), schema=SCHEMA)
    for name in ("confirmation", "tracking"):
        op.alter_column("vendor_confirmations", name, existing_type=sa.String(40), type_=sa.String(80), nullable=True, schema=SCHEMA)
    tables = _tables()
    if "goods_receipts" not in tables:
        op.create_table(
            "goods_receipts", sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("org_id", sa.Integer, sa.ForeignKey(f"{SCHEMA}.organizations.id"), nullable=False),
            sa.Column("po_number", sa.String(40), nullable=False), sa.Column("quantity", sa.Integer, nullable=False),
            sa.Column("condition_ok", sa.Boolean, nullable=False), sa.Column("received_on", sa.Date, nullable=False),
            sa.Column("note", sa.Text), sa.Column("source", sa.String(20), nullable=False),
            sa.Column("recorded_by", sa.String(200), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("org_id", "po_number", name="uq_goods_receipts_org_po"), schema=SCHEMA)
    if "vendor_invoices" not in tables:
        op.create_table(
            "vendor_invoices", sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("org_id", sa.Integer, sa.ForeignKey(f"{SCHEMA}.organizations.id"), nullable=False),
            sa.Column("po_number", sa.String(40), nullable=False), sa.Column("vendor_id", sa.Integer, nullable=False),
            sa.Column("invoice_number", sa.String(60), nullable=False), sa.Column("quantity", sa.Integer, nullable=False),
            sa.Column("unit_price", sa.Integer, nullable=False), sa.Column("total", sa.Integer, nullable=False),
            sa.Column("source", sa.String(20), nullable=False), sa.Column("recorded_by", sa.String(200), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("org_id", "po_number", name="uq_vendor_invoices_org_po"),
            sa.UniqueConstraint("org_id", "vendor_id", "invoice_number", name="uq_vendor_invoices_org_vendor_number"), schema=SCHEMA)


def downgrade():
    for name in ("vendor_invoices", "goods_receipts"):
        if name in _tables():
            op.drop_table(name, schema=SCHEMA)
    op.execute(f"UPDATE {SCHEMA}.vendor_confirmations SET confirmation = left(coalesce(confirmation, ''), 40), tracking = left(coalesce(tracking, ''), 40)")
    for name in ("confirmation", "tracking"):
        op.alter_column("vendor_confirmations", name, existing_type=sa.String(80), type_=sa.String(40), nullable=False, schema=SCHEMA)
    have = _columns()
    for name, _, _ in NEW_COLUMNS:
        if name in have:
            op.drop_column("vendor_confirmations", name, schema=SCHEMA)
