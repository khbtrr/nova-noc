from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.alert import Alert, AlertSeverity
from app.models.device import Device, DeviceStatus, DeviceType
from app.notifications.telegram_worker import _on_callback_query


class _FakeRouterOSApi:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, path: str, **kwargs):
        self.calls.append((path, kwargs))
        if path == "/interface/print":
            return [{".id": "*1", "name": "sfplus1-JLM"}]
        if path == "/tool/ping":
            return [{"avg-rtt": "4ms", "packet-loss": 0}]
        return []


async def _seed_mikrotik_device(db_session: AsyncSession) -> Device:
    dev = Device(
        name="Router-Edge",
        host="10.20.0.1",
        device_type=DeviceType.MIKROTIK,
        port=8728,
        username="admin",
        password="secret",
        status=DeviceStatus.ONLINE,
    )
    db_session.add(dev)
    await db_session.commit()
    await db_session.refresh(dev)
    return dev


async def test_remediation_api_actions_logs_and_rbac(
    async_client: AsyncClient,
    db_session: AsyncSession,
    admin_headers: dict[str, str],
    viewer_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
):
    device = await _seed_mikrotik_device(db_session)
    fake_api = _FakeRouterOSApi()

    monkeypatch.setattr("app.services.remediation_service._get_routeros_api", lambda _dev: fake_api)
    monkeypatch.setattr("app.services.remediation_service.time.sleep", lambda _s: None)
    monkeypatch.setattr(
        "app.services.remediation_service.ping_host",
        AsyncMock(return_value={"latency_ms": 2.4, "packet_loss": 0.0}),
    )

    forbidden = await async_client.post(
        "/api/remediation/execute",
        headers=viewer_headers,
        json={"device_id": device.id, "action_type": "FLUSH_DNS"},
    )
    assert forbidden.status_code == 403

    flush_res = await async_client.post(
        "/api/remediation/execute",
        headers=admin_headers,
        json={"device_id": device.id, "action_type": "FLUSH_DNS"},
    )
    assert flush_res.status_code == 200
    assert flush_res.json()["success"] is True
    assert any(path == "/ip/dns/cache/flush" for path, _ in fake_api.calls)

    restart_res = await async_client.post(
        "/api/remediation/execute",
        headers=admin_headers,
        json={"device_id": device.id, "action_type": "RESTART_INTERFACE", "target": "sfplus1-JLM"},
    )
    assert restart_res.status_code == 200
    assert restart_res.json()["success"] is True
    called_paths = [p for p, _ in fake_api.calls]
    assert "/interface/disable" in called_paths
    assert "/interface/enable" in called_paths

    diag_res = await async_client.post(
        "/api/remediation/execute",
        headers=admin_headers,
        json={"device_id": device.id, "action_type": "RUN_DIAGNOSTICS"},
    )
    assert diag_res.status_code == 200
    assert diag_res.json()["success"] is True

    alert = Alert(
        device_id=device.id,
        severity=AlertSeverity.CRITICAL,
        metric_name="cpu_load",
        metric_value=96.0,
        threshold_value=90.0,
        message="CPU spike",
        is_acknowledged=False,
        is_resolved=False,
    )
    db_session.add(alert)
    await db_session.commit()

    ack_res = await async_client.post(
        "/api/remediation/execute",
        headers=admin_headers,
        json={"device_id": device.id, "action_type": "ACKNOWLEDGE"},
    )
    assert ack_res.status_code == 200
    assert ack_res.json()["success"] is True

    logs_res = await async_client.get(f"/api/remediation/logs/{device.id}", headers=viewer_headers)
    assert logs_res.status_code == 200
    logs = logs_res.json()
    assert len(logs) == 4
    assert all(entry["executed_by"] == "admin" for entry in logs)


async def test_telegram_callback_fails_closed_when_whitelist_empty_or_unmatched(
    monkeypatch: pytest.MonkeyPatch,
):
    exec_mock = AsyncMock(return_value={"success": True, "message": "Done"})
    monkeypatch.setattr("app.notifications.telegram_worker.execute_remediation", exec_mock)

    def _make_update(user_id: int, data: str = "act:flush_dns:1:global"):
        answer_mock = AsyncMock()
        edit_mock = AsyncMock()
        query = SimpleNamespace(
            data=data,
            from_user=SimpleNamespace(id=user_id, username="noc_op", first_name="NOC"),
            message=SimpleNamespace(text="Alert text", caption=None),
            answer=answer_mock,
            edit_message_text=edit_mock,
        )
        return SimpleNamespace(callback_query=query), answer_mock

    # Empty TELEGRAM_ADMIN_IDS must reject execution (fail-closed).
    monkeypatch.setattr(settings, "TELEGRAM_ADMIN_IDS", "")
    update_empty, answer_empty = _make_update(user_id=777001)
    await _on_callback_query(update_empty, SimpleNamespace())
    assert exec_mock.await_count == 0
    answer_empty.assert_awaited_once()
    assert answer_empty.await_args.kwargs.get("show_alert") is True

    # Non-whitelisted user ID must reject execution.
    monkeypatch.setattr(settings, "TELEGRAM_ADMIN_IDS", "100200,300400")
    update_unauth, answer_unauth = _make_update(user_id=999999)
    await _on_callback_query(update_unauth, SimpleNamespace())
    assert exec_mock.await_count == 0
    answer_unauth.assert_awaited_once()
    assert answer_unauth.await_args.kwargs.get("show_alert") is True

    # Whitelisted user ID is permitted to execute.
    class _DummySessionCtx:
        async def __aenter__(self):
            return SimpleNamespace()

        async def __aexit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr("app.notifications.telegram_worker.async_session_maker", lambda: _DummySessionCtx())
    update_ok, _ = _make_update(user_id=300400)
    await _on_callback_query(update_ok, SimpleNamespace())
    assert exec_mock.await_count == 1
    assert exec_mock.await_args.kwargs["trigger_channel"] == "TELEGRAM"
