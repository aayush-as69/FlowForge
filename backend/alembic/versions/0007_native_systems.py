"""Add the FlowForge-native systems of record: cost centres, stakeholders, employees, ERP documents, ledger, documents, vendor confirmations."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "0007_native_systems"
down_revision = "0006_request_uniqueness_indexes"
branch_labels = None
depends_on = None
SCHEMA = "flowforge"
ORG = sa.ForeignKey(f"{SCHEMA}.organizations.id")


def _tables() -> set[str]:
    return set(inspect(op.get_bind()).get_table_names(schema=SCHEMA))


def _create(name: str, *cols, **kw) -> None:
    if name not in _tables():
        op.create_table(name, sa.Column("id", sa.Integer, primary_key=True), sa.Column("org_id", sa.Integer, ORG, nullable=False), *cols,
                        schema=SCHEMA, **kw)


def upgrade():
    _create("cost_centers",
            sa.Column("code", sa.String(40), nullable=False), sa.Column("name", sa.String(120), nullable=False),
            sa.Column("department", sa.String(100)), sa.Column("manager", sa.String(200)), sa.Column("location", sa.String(100)),
            sa.Column("annual_budget", sa.Integer, nullable=False, server_default="4800000"),
            sa.UniqueConstraint("org_id", "code", name="uq_cost_centers_org_code"))
    _create("stakeholders",
            sa.Column("name", sa.String(200), nullable=False), sa.Column("email", sa.String(255)), sa.Column("department", sa.String(100)),
            sa.Column("cost_center", sa.String(40)), sa.Column("manager", sa.String(200)), sa.Column("location", sa.String(100)))
    _create("employees",
            sa.Column("employee_no", sa.String(40), nullable=False), sa.Column("name", sa.String(200), nullable=False),
            sa.Column("department", sa.String(100)), sa.Column("start_date", sa.Date),
            sa.Column("status", sa.String(20), nullable=False, server_default="active"),
            sa.Column("equipment_status", sa.String(40), nullable=False, server_default="none issued"),
            sa.UniqueConstraint("org_id", "employee_no", name="uq_employees_org_no"))
    _create("erp_documents",
            sa.Column("doc_type", sa.String(20), nullable=False, server_default="PO"), sa.Column("reference", sa.String(80), nullable=False),
            sa.Column("po_number", sa.String(40), nullable=False), sa.Column("vendor_id", sa.Integer),
            sa.Column("amount", sa.Integer, nullable=False), sa.Column("gl_account", sa.String(40), nullable=False),
            sa.Column("status", sa.String(20), nullable=False, server_default="posted"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("org_id", "doc_type", "po_number", name="uq_erp_documents_org_type_po"))
    _create("ledger_entries",
            sa.Column("kind", sa.String(20), nullable=False), sa.Column("reference", sa.String(80), nullable=False),
            sa.Column("po_number", sa.String(40), nullable=False), sa.Column("cost_center", sa.String(40)),
            sa.Column("amount", sa.Integer, nullable=False), sa.Column("variance", sa.Integer, nullable=False, server_default="0"),
            sa.Column("matched", sa.Boolean), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("org_id", "kind", "po_number", name="uq_ledger_org_kind_po"))
    _create("stored_documents",
            sa.Column("name", sa.String(300), nullable=False), sa.Column("ref", sa.String(400), nullable=False),
            sa.Column("content", sa.Text, nullable=False), sa.Column("sha1", sa.String(40), nullable=False),
            sa.Column("size", sa.Integer, nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("org_id", "ref", name="uq_stored_documents_org_ref"))
    _create("vendor_confirmations",
            sa.Column("po_number", sa.String(40), nullable=False), sa.Column("vendor_id", sa.Integer, nullable=False),
            sa.Column("confirmation", sa.String(40), nullable=False), sa.Column("tracking", sa.String(40), nullable=False),
            sa.Column("eta_date", sa.Date), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("org_id", "po_number", name="uq_vendor_confirmations_org_po"))
    _indexes()


def _indexes() -> None:
    insp = inspect(op.get_bind())
    for table, name, cols in (("stakeholders", "ix_stakeholders_org_email", ["org_id", "email"]),
                              ("ledger_entries", "ix_ledger_org_cost_center", ["org_id", "cost_center"])):
        if name not in {i["name"] for i in insp.get_indexes(table, schema=SCHEMA)}:
            op.create_index(name, table, cols, schema=SCHEMA)


def downgrade():
    for name in ("vendor_confirmations", "stored_documents", "ledger_entries", "erp_documents", "employees", "stakeholders", "cost_centers"):
        if name in _tables():
            op.drop_table(name, schema=SCHEMA)
