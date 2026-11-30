from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.crypto import decrypt_credential, is_encrypted
from app.models.device import Device
from app.schemas.device import DeviceTestResult


async def test_device_crud_encryption_and_rbac(
    async_client: AsyncClient,
    db_session: AsyncSession,
    admin_headers: dict[str, str],
    viewer_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
):
    payload = {
        "name": "Core-CCR2004",
        "host": "10.10.0.1",
        "device_type": "MIKROTIK",
        "port": 8728,
        "username": "noc-admin",
        "password": "RouterPlainPassword!",
        "snmp_community": "private-comm",
        "snmp_version": "2c",
        "poll_interval": 30,
        "group": "Core",
        "location": "Rack A1",
    }

    viewer_create = await async_client.post("/api/devices", headers=viewer_headers, json=payload)
    assert viewer_create.status_code == 403

    create_res = await async_client.post("/api/devices", headers=admin_headers, json=payload)
    assert create_res.status_code == 200
    created = create_res.json()
    dev_id = created["id"]

    assert created["name"] == "Core-CCR2004"
    assert created["has_password"] is True
    assert created["has_snmp_community"] is True
    assert "password" not in created
    assert "snmp_community" not in created

    db_res = await db_session.execute(select(Device).filter(Device.id == dev_id))
    stored_device = db_res.scalar_one()
    assert is_encrypted(stored_device.password) is True
    assert is_encrypted(stored_device.snmp_community) is True
    assert decrypt_credential(stored_device.password) == "RouterPlainPassword!"
    assert decrypt_credential(stored_device.snmp_community) == "private-comm"

    viewer_list = await async_client.get("/api/devices", headers=viewer_headers)
    assert viewer_list.status_code == 200
    assert len(viewer_list.json()) == 1

    viewer_update = await async_client.put(
        f"/api/devices/{dev_id}",
        headers=viewer_headers,
        json={"location": "Unauthorized"},
    )
    assert viewer_update.status_code == 403

    # Empty password on update must preserve existing encrypted password.
    update_res = await async_client.put(
        f"/api/devices/{dev_id}",
        headers=admin_headers,
        json={"name": "Core-CCR2004-Edge", "password": ""},
    )
    assert update_res.status_code == 200
    assert update_res.json()["name"] == "Core-CCR2004-Edge"
    assert update_res.json()["has_password"] is True

    snooze_forbidden = await async_client.post(
        f"/api/devices/{dev_id}/snooze",
        headers=viewer_headers,
        json={"duration_minutes": 30, "reason": "Upgrade"},
    )
    assert snooze_forbidden.status_code == 403

    snooze_res = await async_client.post(
        f"/api/devices/{dev_id}/snooze",
        headers=admin_headers,
        json={"duration_minutes": 30, "reason": "Firmware upgrade"},
    )
    assert snooze_res.status_code == 200
    assert snooze_res.json()["is_snoozed"] is True
    assert snooze_res.json()["snooze_reason"] == "Firmware upgrade"

    unsnooze_res = await async_client.post(f"/api/devices/{dev_id}/unsnooze", headers=admin_headers)
    assert unsnooze_res.status_code == 200
    assert unsnooze_res.json()["is_snoozed"] is False

    monkeypatch.setattr(
        "app.services.device_service._run_connectivity_probe",
        AsyncMock(return_value=DeviceTestResult(success=True, message="Connected")),
    )
    test_res = await async_client.post(f"/api/devices/{dev_id}/test", headers=viewer_headers)
    assert test_res.status_code == 200
    assert test_res.json()["success"] is True

    viewer_delete = await async_client.delete(f"/api/devices/{dev_id}", headers=viewer_headers)
    assert viewer_delete.status_code == 403

    delete_res = await async_client.delete(f"/api/devices/{dev_id}", headers=admin_headers)
    assert delete_res.status_code == 200

    missing_res = await async_client.get(f"/api/devices/{dev_id}", headers=admin_headers)
    assert missing_res.status_code == 404
