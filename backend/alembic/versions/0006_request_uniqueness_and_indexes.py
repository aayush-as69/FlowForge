"""One workflow per request, plus tenant-scoped indexes for the dashboard and audit queries."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "0006_request_uniqueness_indexes"
down_revision = "0005_user_session_version"
branch_labels = None
depends_on = None
SCHEMA = "flowforge"

INDEXES = [
    ("workflows", "ix_workflows_org_status_created", ["org_id", "status", "created_at"], False),
    ("audit_events", "ix_audit_events_org_ts", ["org_id", "ts"], False),
    ("audit_events", "ix_audit_events_org_action", ["org_id", "action"], False),
    ("api_metrics", "ix_api_metrics_org_id_id", ["org_id", "id"], False),
]


def _index_names(table: str) -> set[str]:
    return {i["name"] for i in inspect(op.get_bind()).get_indexes(table, schema=SCHEMA)}


def upgrade():
    # Before enforcing uniqueness, detach duplicate workflows left by the old execute race: the earliest workflow keeps
    # the request link, later ones keep their data but no longer claim the same request.
    op.execute(sa.text(
        f"UPDATE {SCHEMA}.workflows SET request_id = NULL WHERE request_id IS NOT NULL AND id NOT IN "
        f"(SELECT MIN(id) FROM {SCHEMA}.workflows WHERE request_id IS NOT NULL GROUP BY request_id)"))
    if "uq_workflows_request_id" not in _index_names("workflows"):
        op.create_index("uq_workflows_request_id", "workflows", ["request_id"], unique=True, schema=SCHEMA)
    for table, name, cols, unique in INDEXES:
        if name not in _index_names(table):
            op.create_index(name, table, cols, unique=unique, schema=SCHEMA)


def downgrade():
    for table, name, _cols, _u in [("workflows", "uq_workflows_request_id", None, None), *INDEXES]:
        if name in _index_names(table):
            op.drop_index(name, table_name=table, schema=SCHEMA)
