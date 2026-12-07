from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.future import select

from app.models.alert import Alert, AlertSeverity
from app.models.alert_rule import AlertRule
from app.models.device import Device, DeviceStatus, DeviceType
from app.services import alert_service
from app.services.seed_service import seed_initial_data


@pytest.fixture(autouse=True)
def _reset_offline_counters():
    alert_service._offline_failure_counters.clear()
    yield
    alert_service._offline_failure_counters.clear()


@pytest.mark.asyncio
async def test_device_offline_warning_critical_antispam_and_recovery(db_session, monkeypatch):
    tg_mock = AsyncMock(return_value=True)
    ws_mock = AsyncMock()
    monkeypatch.setattr(alert_service, "send_telegram_message", tg_mock)
    monkeypatch.setattr(alert_service.manager, "broadcast", ws_mock)

    device = Device(
        name="Core-Router-01",
        host="10.0.0.1",
        device_type=DeviceType.MIKROTIK,
        status=DeviceStatus.ONLINE,
        is_enabled=True,
        last_seen=datetime.now(timezone.utc),
    )
    rule = AlertRule(
        device_id=None,
        metric_name="device_offline",
        condition="gt",
        warning_threshold=2.0,
        critical_threshold=4.0,
        is_enabled=True,
    )
    db_session.add_all([device, rule])
    await db_session.commit()
    await db_session.refresh(device)

    # 1st failed poll: below warning threshold
    await alert_service.evaluate_device_offline(db_session, device.id)
    alerts = (await db_session.execute(select(Alert))).scalars().all()
    assert len(alerts) == 0
    assert tg_mock.await_count == 0

    # 2nd failed poll: hits WARNING threshold
    await alert_service.evaluate_device_offline(db_session, device.id)
    alerts = (await db_session.execute(select(Alert))).scalars().all()
    assert len(alerts) == 1
    assert alerts[0].severity == AlertSeverity.WARNING
    assert alerts[0].metric_name == "device_offline"
    assert tg_mock.await_count == 1
    assert "Perangkat Mati (OFFLINE)" in tg_mock.await_args.args[0]

    # 3rd failed poll: still WARNING, should NOT spam duplicate WARNING
    await alert_service.evaluate_device_offline(db_session, device.id)
    alerts = (await db_session.execute(select(Alert))).scalars().all()
    assert len(alerts) == 1
    assert tg_mock.await_count == 1

    # 4th failed poll: escalates to CRITICAL
    await alert_service.evaluate_device_offline(db_session, device.id)
    alerts = (await db_session.execute(select(Alert).order_by(Alert.id))).scalars().all()
    assert len(alerts) == 2
    assert alerts[1].severity == AlertSeverity.CRITICAL
    assert tg_mock.await_count == 2

    # 5th failed poll: already CRITICAL, should NOT spam
    await alert_service.evaluate_device_offline(db_session, device.id)
    alerts = (await db_session.execute(select(Alert))).scalars().all()
    assert len(alerts) == 2
    assert tg_mock.await_count == 2

    # Device comes back ONLINE -> auto-resolves all active offline alerts and sends recovery
    await alert_service.resolve_device_offline(db_session, device.id)
    alerts = (await db_session.execute(select(Alert))).scalars().all()
    assert all(a.is_resolved for a in alerts)
    assert all(a.resolved_at is not None for a in alerts)
    assert tg_mock.await_count == 3
    assert "Perangkat Kembali ONLINE" in tg_mock.await_args.args[0]
    assert device.id not in alert_service._offline_failure_counters

    # Repeated resolve when already online -> no extra recovery message
    await alert_service.resolve_device_offline(db_session, device.id)
    assert tg_mock.await_count == 3


@pytest.mark.asyncio
async def test_device_offline_disabled_rule_does_not_alert(db_session, monkeypatch):
    tg_mock = AsyncMock(return_value=True)
    monkeypatch.setattr(alert_service, "send_telegram_message", tg_mock)
    monkeypatch.setattr(alert_service.manager, "broadcast", AsyncMock())

    device = Device(
        name="Branch-SW-01",
        host="10.0.0.2",
        device_type=DeviceType.SNMP,
        status=DeviceStatus.ONLINE,
        is_enabled=True,
    )
    rule = AlertRule(
        device_id=None,
        metric_name="device_offline",
        condition="gt",
        warning_threshold=1.0,
        critical_threshold=2.0,
        is_enabled=False,
    )
    db_session.add_all([device, rule])
    await db_session.commit()
    await db_session.refresh(device)

    for _ in range(4):
        await alert_service.evaluate_device_offline(db_session, device.id)

    alerts = (await db_session.execute(select(Alert))).scalars().all()
    assert len(alerts) == 0
    assert tg_mock.await_count == 0


@pytest.mark.asyncio
async def test_poll_device_respects_snooze_when_offline(db_session, monkeypatch):
    from contextlib import asynccontextmanager
    from app.collectors import scheduler

    tg_mock = AsyncMock(return_value=True)
    monkeypatch.setattr(alert_service, "send_telegram_message", tg_mock)
    monkeypatch.setattr(alert_service.manager, "broadcast", AsyncMock())
    monkeypatch.setattr(scheduler.manager, "broadcast", AsyncMock())

    device = Device(
        name="Maint-Router",
        host="10.0.0.3",
        device_type=DeviceType.MIKROTIK,
        status=DeviceStatus.ONLINE,
        is_enabled=True,
        is_snoozed=True,
        snooze_until=datetime.now(timezone.utc) + timedelta(hours=1),
        snooze_reason="Scheduled firmware upgrade",
    )
    rule = AlertRule(
        device_id=None,
        metric_name="device_offline",
        condition="gt",
        warning_threshold=1.0,
        critical_threshold=1.0,
        is_enabled=True,
    )
    db_session.add_all([device, rule])
    await db_session.commit()
    await db_session.refresh(device)

    @asynccontextmanager
    async def _fake_session_maker():
        yield db_session

    class _OfflineCollector:
        async def collect(self, _device):
            return None

    monkeypatch.setattr(scheduler, "async_session_maker", _fake_session_maker)
    monkeypatch.setattr(scheduler, "MikrotikCollector", lambda: _OfflineCollector())

    await scheduler.poll_device(device.id)
    await db_session.refresh(device)

    assert device.status == DeviceStatus.OFFLINE
    alerts = (await db_session.execute(select(Alert))).scalars().all()
    assert len(alerts) == 0
    assert tg_mock.await_count == 0


@pytest.mark.asyncio
async def test_seed_initial_data_includes_device_offline_rule(db_session):
    await seed_initial_data(db_session)
    rules = (await db_session.execute(select(AlertRule))).scalars().all()
    offline_rules = [r for r in rules if r.metric_name == "device_offline"]
    assert len(offline_rules) == 1
    assert offline_rules[0].warning_threshold == 2.0
    assert offline_rules[0].critical_threshold == 3.0
    assert offline_rules[0].is_enabled is True
