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
        assert cur.fetchone()[0].startswith("0005")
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
