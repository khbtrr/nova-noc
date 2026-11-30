from httpx import AsyncClient


async def test_login_and_me_flow(async_client: AsyncClient):
    login_res = await async_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "AdminStrongPass123!"},
    )
    assert login_res.status_code == 200
    body = login_res.json()
    assert "access_token" in body
    assert body["token_type"] == "bearer"

    me_res = await async_client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert me_res.status_code == 200
    me_data = me_res.json()
    assert me_data["username"] == "admin"
    assert me_data["role"] == "ADMIN"


async def test_login_rejects_invalid_credentials(async_client: AsyncClient):
    bad_pw = await async_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "WrongPassword"},
    )
    assert bad_pw.status_code == 401

    unknown_user = await async_client.post(
        "/api/auth/login",
        json={"username": "nobody", "password": "AdminStrongPass123!"},
    )
    assert unknown_user.status_code == 401

    invalid_token = await async_client.get(
        "/api/auth/me",
        headers={"Authorization": "Bearer invalid.jwt.token"},
    )
    assert invalid_token.status_code == 401


async def test_user_management_rbac_and_lifecycle(
    async_client: AsyncClient,
    admin_headers: dict[str, str],
    viewer_headers: dict[str, str],
):
    forbidden_list = await async_client.get("/api/users", headers=viewer_headers)
    assert forbidden_list.status_code == 403

    forbidden_create = await async_client.post(
        "/api/users",
        headers=viewer_headers,
        json={
            "username": "rogue",
            "email": "rogue@nova.local",
            "password": "Password123!",
            "role": "ADMIN",
        },
    )
    assert forbidden_create.status_code == 403

    create_res = await async_client.post(
        "/api/users",
        headers=admin_headers,
        json={
            "username": "operator1",
            "email": "operator1@nova.local",
            "password": "OperatorPass123!",
            "role": "VIEWER",
        },
    )
    assert create_res.status_code == 201
    created_user = create_res.json()
    user_id = created_user["id"]
    assert created_user["username"] == "operator1"
    assert created_user["role"] == "VIEWER"

    update_res = await async_client.put(
        f"/api/users/{user_id}",
        headers=admin_headers,
        json={"role": "ADMIN", "is_active": True},
    )
    assert update_res.status_code == 200
    assert update_res.json()["role"] == "ADMIN"

    reset_res = await async_client.post(
        f"/api/users/{user_id}/reset-password",
        headers=admin_headers,
        json={"new_password": "UpdatedPass456!"},
    )
    assert reset_res.status_code == 200

    relogin = await async_client.post(
        "/api/auth/login",
        json={"username": "operator1", "password": "UpdatedPass456!"},
    )
    assert relogin.status_code == 200

    # Default admin account cannot be deleted.
    users_list = (await async_client.get("/api/users", headers=admin_headers)).json()
    default_admin_id = next(u["id"] for u in users_list if u["username"] == "admin")
    del_admin_res = await async_client.delete(f"/api/users/{default_admin_id}", headers=admin_headers)
    assert del_admin_res.status_code == 400

    del_res = await async_client.delete(f"/api/users/{user_id}", headers=admin_headers)
    assert del_res.status_code == 200
