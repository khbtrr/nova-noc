from datetime import datetime, timezone
from pathlib import Path

import pytest
import sqlalchemy as sa
from cryptography.fernet import Fernet
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.config import settings
from app.core.crypto import (
    _derived_jwt_fernet_key,
    can_decrypt_with_current_key,
    decrypt_credential,
    migrate_device_credentials,
    validate_production_secrets,
)
from app.database import Base
from app.db_migrate import run_migrations
from app.models.device import Device, DeviceStatus, DeviceType
from app.models.user import User, UserRole


def test_production_secret_fail_fast(monkeypatch: pytest.MonkeyPatch):
    valid_fernet = Fernet.generate_key().decode("utf-8")
    strong_jwt = "x" * 40

    monkeypatch.setattr(settings, "DEBUG", False)

    monkeypatch.setattr(settings, "JWT_SECRET_KEY", "secret")
    monkeypatch.setattr(settings, "FERNET_SECRET_KEY", valid_fernet)
    monkeypatch.setattr(settings, "DEFAULT_ADMIN_PASSWORD", "StrongAdminPw!99")
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        validate_production_secrets()

    monkeypatch.setattr(settings, "JWT_SECRET_KEY", strong_jwt)
    monkeypatch.setattr(settings, "FERNET_SECRET_KEY", "")
    with pytest.raises(RuntimeError, match="FERNET_SECRET_KEY"):
        validate_production_secrets()

    monkeypatch.setattr(settings, "FERNET_SECRET_KEY", valid_fernet)
    monkeypatch.setattr(settings, "DEFAULT_ADMIN_PASSWORD", "admin123")
    with pytest.raises(RuntimeError, match="DEFAULT_ADMIN_PASSWORD"):
        validate_production_secrets()

    monkeypatch.setattr(settings, "DEFAULT_ADMIN_PASSWORD", "StrongAdminPw!99")
    validate_production_secrets()


async def test_legacy_fernet_key_auto_migration(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
):
    legacy_jwt = "legacy-jwt-secret-used-for-derivation-12345"
    monkeypatch.setattr(settings, "JWT_SECRET_KEY", legacy_jwt)

    legacy_cipher = Fernet(_derived_jwt_fernet_key(legacy_jwt)).encrypt(b"MikroTikPass!").decode("utf-8")
    dev = Device(
        name="Legacy-Router",
        host="192.168.88.1",
        device_type=DeviceType.MIKROTIK,
        port=8728,
        username="admin",
        password=legacy_cipher,
        snmp_community="plaintext-comm",
        status=DeviceStatus.OFFLINE,
    )
    db_session.add(dev)
    await db_session.commit()

    new_fernet_key = Fernet.generate_key().decode("utf-8")
    monkeypatch.setattr(settings, "FERNET_SECRET_KEY", new_fernet_key)
    monkeypatch.setattr(settings, "DEBUG", False)

    assert can_decrypt_with_current_key(dev.password) is False

    migrated = await migrate_device_credentials(db_session)
    assert migrated == 1

    await db_session.refresh(dev)
    assert can_decrypt_with_current_key(dev.password) is True
    assert can_decrypt_with_current_key(dev.snmp_community) is True
    assert decrypt_credential(dev.password) == "MikroTikPass!"
    assert decrypt_credential(dev.snmp_community) == "plaintext-comm"


def test_alembic_upgrade_and_legacy_stamp(tmp_path: Path):
    fresh_db = tmp_path / "fresh.sqlite3"
    fresh_url = f"sqlite+aiosqlite:///{fresh_db.as_posix()}"

    outcome = run_migrations(fresh_url)
    assert outcome == "upgraded"

    sync_engine = sa.create_engine(f"sqlite:///{fresh_db.as_posix()}")
    try:
        tables = set(sa.inspect(sync_engine).get_table_names())
        assert {
            "users",
            "devices",
            "alerts",
            "alert_rules",
            "remediation_logs",
            "syslog_messages",
            "topology_layouts",
            "alembic_version",
        }.issubset(tables)
    finally:
        sync_engine.dispose()

    # Simulate pre-Alembic database created via create_all with existing data.
    legacy_db = tmp_path / "legacy.sqlite3"
    legacy_sync = sa.create_engine(f"sqlite:///{legacy_db.as_posix()}")
    try:
        Base.metadata.create_all(legacy_sync)
        with legacy_sync.begin() as conn:
            conn.execute(
                sa.insert(User.__table__).values(
                    username="existing_admin",
                    email="existing@nova.local",
                    hashed_password="hash",
                    role=UserRole.ADMIN,
                    is_active=True,
                    created_at=datetime.now(timezone.utc),
                )
            )
    finally:
        legacy_sync.dispose()

    legacy_url = f"sqlite+aiosqlite:///{legacy_db.as_posix()}"
    stamp_outcome = run_migrations(legacy_url)
    assert stamp_outcome == "stamped"

    verify_sync = sa.create_engine(f"sqlite:///{legacy_db.as_posix()}")
    try:
        with verify_sync.connect() as conn:
            ver = conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one()
            user_count = conn.execute(sa.text("SELECT COUNT(*) FROM users WHERE username = 'existing_admin'")).scalar_one()
            assert ver == "0001_initial_schema"
            assert user_count == 1
    finally:
        verify_sync.dispose()
