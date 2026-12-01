from fastapi.testclient import TestClient

from app.core.security import decrypt_secret, encrypt_secret, mask_secret


def test_secret_encryption_and_masking():
    raw = "BSA_test_key_1234567890"
    encrypted = encrypt_secret(raw)
    assert encrypted != raw
    assert decrypt_secret(encrypted) == raw
    assert mask_secret(raw) == "BSA_••••7890"
    assert mask_secret("short") == "*****"
    assert decrypt_secret("invalid-ciphertext") == ""


def test_auth_register_login_and_me(client: TestClient):
    status_res = client.get("/api/v1/auth/status")
    assert status_res.status_code == 200

    reg_res = client.post(
        "/api/v1/auth/register",
        json={"email": "newuser@example.com", "password": "StrongPassword!99", "full_name": "Alice"},
    )
    assert reg_res.status_code == 201
    token = reg_res.json()["access_token"]
    assert reg_res.json()["user"]["email"] == "newuser@example.com"

    me_res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_res.status_code == 200
    assert me_res.json()["full_name"] == "Alice"

    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "newuser@example.com", "password": "WrongPassword"},
    )
    assert bad_login.status_code == 401

    good_login = client.post(
        "/api/v1/auth/login",
        json={"email": "newuser@example.com", "password": "StrongPassword!99"},
    )
    assert good_login.status_code == 200
    assert good_login.json()["access_token"]

    unauth_me = client.get("/api/v1/auth/me")
    assert unauth_me.status_code == 401
