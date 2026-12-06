"""Seeding must add the demo identities to an organisation that already exists (e.g. one made by create_admin.py)."""
from app.core import db as database
from app.core.security import verify_password
from app.models import Organization, User
from app.services import seed


def _fresh_org_without_demo_users():
    database.Base.metadata.drop_all(database.engine)
    database.init_db()
    session = database.SessionLocal()
    seed.seed_base(session, include_demo_users=False)
    assert session.query(User).count() == 0
    return session


def test_seed_adds_demo_users_to_existing_org():
    db = _fresh_org_without_demo_users()
    try:
        org = db.query(Organization).first()
        seed.seed_base(db)
        emails = {u.email for u in db.query(User).filter(User.org_id == org.id)}
        assert emails == {email for email, *_ in seed.USERS}
        assert db.query(Organization).count() == 1
    finally:
        db.close()


def test_seed_is_idempotent_and_keeps_existing_users():
    db = _fresh_org_without_demo_users()
    try:
        seed.seed_base(db)
        admin = db.query(User).filter(User.email == "admin@flowforge.demo").one()
        admin_hash = admin.password_hash
        count = db.query(User).count()
        seed.seed_base(db)
        assert db.query(User).count() == count
        assert db.query(User).filter(User.email == "admin@flowforge.demo").one().password_hash == admin_hash
        assert verify_password("test-only-demo-password", admin_hash)
    finally:
        db.close()


def test_seed_without_demo_users_flag_adds_none_to_existing_org():
    db = _fresh_org_without_demo_users()
    try:
        seed.seed_base(db, include_demo_users=False)
        assert db.query(User).count() == 0
    finally:
        db.close()
