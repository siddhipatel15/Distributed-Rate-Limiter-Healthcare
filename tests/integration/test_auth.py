"""Integration tests for authentication, JWT validation, and registration security."""

from __future__ import annotations

import datetime as dt

import jwt
import pytest

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_register_login_and_me_flow(client):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Riya Desai",
            "email": "Riya.Desai@Example.COM",
            "password": "StrongPassword!2027",
        },
    )
    assert reg.status_code == 201
    user = reg.json()["data"]
    assert user["email"] == "riya.desai@example.com"
    assert user["role"] == "patient"
    assert "password_hash" not in user

    # Duplicate email returns 409
    dup = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Riya Duplicate",
            "email": "riya.desai@example.com",
            "password": "AnotherPassword!2027",
        },
    )
    assert dup.status_code == 409

    # Login succeeds
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "riya.desai@example.com", "password": "StrongPassword!2027"},
    )
    assert login.status_code == 200
    assert login.headers.get("Cache-Control") == "no-store"
    token = login.json()["data"]["access_token"]

    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["data"]["id"] == user["id"]


@pytest.mark.asyncio
async def test_public_registration_rejects_role_privilege_escalation(client):
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Attacker",
            "email": "attacker@example.com",
            "password": "StrongPassword!2027",
            "role": "admin",
        },
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_expired_and_invalid_jwt_rejected(client, app_instance, create_user_and_token):
    user, _ = await create_user_and_token()
    bad = await client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert bad.status_code == 401

    now = dt.datetime.now(dt.UTC)
    expired_payload = {
        "sub": str(user.id),
        "role": user.role,
        "iat": int((now - dt.timedelta(hours=2)).timestamp()),
        "exp": int((now - dt.timedelta(hours=1)).timestamp()),
        "jti": "expired-jti-1",
        "iss": app_instance.state.settings.jwt_issuer,
        "aud": app_instance.state.settings.jwt_audience,
    }
    expired_token = jwt.encode(
        expired_payload,
        app_instance.state.settings.jwt_secret_key,
        algorithm=app_instance.state.settings.jwt_algorithm,
    )
    exp_resp = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_token}"}
    )
    assert exp_resp.status_code == 401
