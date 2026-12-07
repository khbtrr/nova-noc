from typing import AsyncGenerator
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.core.dependencies import get_db
from app.core.security import create_access_token, hash_password
from app.database import Base
from app.main import app
from app.models.user import User, UserRole
from app import models as _models  # noqa: F401


@pytest.fixture(autouse=True)
def _force_debug_mode_in_tests(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "JWT_SECRET_KEY", "test-jwt-secret-key-at-least-32-chars-long")
    monkeypatch.setattr(settings, "DEFAULT_ADMIN_USERNAME", "admin")


@pytest.fixture(autouse=True)
def _mock_scheduler_jobs(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("app.services.device_service.update_device_job", AsyncMock())
    monkeypatch.setattr("app.services.device_service.remove_device_job", lambda _id: None)


@pytest_asyncio.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    test_engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)

    async with session_factory() as session:
        admin_user = User(
            username="admin",
            email="admin@nova.local",
            hashed_password=hash_password("AdminStrongPass123!"),
            role=UserRole.ADMIN,
            is_active=True,
        )
        viewer_user = User(
            username="viewer",
            email="viewer@nova.local",
            hashed_password=hash_password("ViewerStrongPass123!"),
            role=UserRole.VIEWER,
            is_active=True,
        )
        session.add_all([admin_user, viewer_user])
        await session.commit()

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db

    async with session_factory() as session:
        yield session

    app.dependency_overrides.clear()
    await test_engine.dispose()


@pytest_asyncio.fixture
async def async_client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest_asyncio.fixture
async def admin_headers(db_session: AsyncSession) -> dict[str, str]:
    from sqlalchemy.future import select

    res = await db_session.execute(select(User).filter(User.username == "admin"))
    admin = res.scalar_one()
    token = create_access_token({"sub": str(admin.id), "role": admin.role.value})
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def viewer_headers(db_session: AsyncSession) -> dict[str, str]:
    from sqlalchemy.future import select

    res = await db_session.execute(select(User).filter(User.username == "viewer"))
    viewer = res.scalar_one()
    token = create_access_token({"sub": str(viewer.id), "role": viewer.role.value})
    return {"Authorization": f"Bearer {token}"}
