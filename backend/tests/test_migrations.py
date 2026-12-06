"""Alembic migrations must actually persist on PostgreSQL (they once ran but were rolled back on connection close)."""
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

TEST_URL = os.getenv("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not TEST_URL.startswith("postgresql"), reason="needs PostgreSQL (set TEST_DATABASE_URL)")

BACKEND = Path(__file__).resolve().parents[1]


def _alembic(url: str, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": url, "SECRET_KEY": "k" * 40, "APP_ENV": "development",
           "PYTHONPATH": os.pathsep.join(filter(None, [str(BACKEND / ".pylibs"), os.environ.get("PYTHONPATH", "")]))}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=120)


def test_upgrade_creates_the_schema_and_round_trips():
    import psycopg2
    from sqlalchemy.engine import make_url

    base = make_url(TEST_URL)
    name = f"ff_mig_{uuid.uuid4().hex[:8]}"
    admin = psycopg2.connect(base.set(database="postgres").render_as_string(hide_password=False).replace("+psycopg2", ""))
    admin.autocommit = True
    admin.cursor().execute(f'CREATE DATABASE "{name}"')
    url = base.set(database=name).render_as_string(hide_password=False)
    try:
        up = _alembic(url, "upgrade", "head")
        assert up.returncode == 0, up.stderr[-800:]
        conn = psycopg2.connect(url.replace("+psycopg2", ""))
        cur = conn.cursor()
        cur.execute("select version_num from flowforge.alembic_version")
        assert cur.fetchone()[0].startswith("0006")
        cur.execute("select column_default from information_schema.columns where table_schema='flowforge' and table_name='users' "
                    "and column_name='session_version'")
        assert cur.fetchone()[0] == "0"
        cur.execute("select count(*) from information_schema.tables where table_schema='flowforge' and table_name in "
                    "('users','workflows','workflow_definitions','audit_events')")
        assert cur.fetchone()[0] == 4
        assert _alembic(url, "downgrade", "-1").returncode == 0
        cur.execute("select version_num from flowforge.alembic_version")
        conn.rollback()
        assert _alembic(url, "upgrade", "head").returncode == 0
        conn.close()
    finally:
        admin.cursor().execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.close()


def test_upgrade_from_an_older_revision_creates_missing_tables_and_indexes():
    """A database that really is at 0003 lacks the reset-token table, session_version and the newer indexes.
    The fresh-install test skips those branches, so recreate that state and upgrade through them."""
    import psycopg2
    from sqlalchemy.engine import make_url

    base = make_url(TEST_URL)
    name = f"ff_mig_{uuid.uuid4().hex[:8]}"
    admin = psycopg2.connect(base.set(database="postgres").render_as_string(hide_password=False).replace("+psycopg2", ""))
    admin.autocommit = True
    admin.cursor().execute(f'CREATE DATABASE "{name}"')
    url = base.set(database=name).render_as_string(hide_password=False)
    try:
        assert _alembic(url, "upgrade", "0003_workflow_definitions").returncode == 0
        conn = psycopg2.connect(url.replace("+psycopg2", ""))
        conn.autocommit = True
        cur = conn.cursor()
        for stmt in ("DROP TABLE IF EXISTS flowforge.password_reset_tokens",
                     "ALTER TABLE flowforge.users DROP COLUMN IF EXISTS session_version",
                     "DROP INDEX IF EXISTS flowforge.uq_workflows_request_id",
                     "DROP INDEX IF EXISTS flowforge.ix_workflows_org_status_created",
                     "DROP INDEX IF EXISTS flowforge.ix_audit_events_org_ts",
                     "DROP INDEX IF EXISTS flowforge.ix_audit_events_org_action",
                     "DROP INDEX IF EXISTS flowforge.ix_api_metrics_org_id_id"):
            cur.execute(stmt)
        up = _alembic(url, "upgrade", "head")
        assert up.returncode == 0, up.stderr[-800:]
        cur.execute("select count(*) from information_schema.tables where table_schema='flowforge' and table_name='password_reset_tokens'")
        assert cur.fetchone()[0] == 1
        cur.execute("select count(*) from information_schema.table_constraints where table_schema='flowforge' "
                    "and table_name='password_reset_tokens' and constraint_type='FOREIGN KEY'")
        assert cur.fetchone()[0] == 1
        cur.execute("select count(*) from pg_indexes where schemaname='flowforge' and indexname in "
                    "('uq_workflows_request_id','ix_workflows_org_status_created','ix_audit_events_org_ts','ix_audit_events_org_action','ix_api_metrics_org_id_id')")
        assert cur.fetchone()[0] == 5
        conn.close()
    finally:
        admin.cursor().execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.close()


def test_new_indexes_can_serve_the_dashboard_and_audit_queries():
    """With sequential scans disabled the planner must choose our indexes: proof they match the queries' shape."""
    import psycopg2
    from sqlalchemy.engine import make_url

    base = make_url(TEST_URL)
    name = f"ff_plan_{uuid.uuid4().hex[:8]}"
    admin = psycopg2.connect(base.set(database="postgres").render_as_string(hide_password=False).replace("+psycopg2", ""))
    admin.autocommit = True
    admin.cursor().execute(f'CREATE DATABASE "{name}"')
    url = base.set(database=name).render_as_string(hide_password=False)
    try:
        assert _alembic(url, "upgrade", "head").returncode == 0
        conn = psycopg2.connect(url.replace("+psycopg2", ""))
        conn.autocommit = True
        cur = conn.cursor()
        cur.execute("SET enable_seqscan = off")
        cur.execute("BEGIN")  # DDL is transactional on PostgreSQL: remove the older single-column indexes, look at plans, roll back
        cur.execute("SELECT indexname FROM pg_indexes WHERE schemaname = 'flowforge' AND tablename IN ('workflows', 'audit_events', 'api_metrics') "
                    "AND indexdef NOT LIKE 'CREATE UNIQUE%' AND indexname NOT IN ('uq_workflows_request_id', 'ix_workflows_org_status_created', "
                    "'ix_audit_events_org_ts', 'ix_audit_events_org_action', 'ix_api_metrics_org_id_id')")
        for (older,) in cur.fetchall():
            cur.execute(f'DROP INDEX IF EXISTS flowforge."{older}"')
        checks = {
            "ix_workflows_org_status_created": "SELECT id FROM flowforge.workflows WHERE org_id = 1 AND status = 'completed' ORDER BY created_at DESC",
            "ix_audit_events_org_ts": "SELECT id FROM flowforge.audit_events WHERE org_id = 1 ORDER BY ts DESC LIMIT 14",
            "ix_audit_events_org_action": "SELECT id FROM flowforge.audit_events WHERE org_id = 1 AND action = 'policy.evaluated'",
        }
        for index, sql in checks.items():
            cur.execute("EXPLAIN " + sql)
            plan = "\n".join(r[0] for r in cur.fetchall())
            assert index in plan, f"{index} not used:\n{plan}"
        cur.execute("ROLLBACK")
        conn.close()
    finally:
        admin.cursor().execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.close()
