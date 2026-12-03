"""Stage 8: authentication, registration, sessions and access control."""

from app import database

from stage8_helpers import (
    CSRF_TOKEN,
    PASSWORD,
    api_patch,
    audit_entries,
    count,
    insert_file,
    login_attempts,
    make_user,
    one,
    sign_in,
)


def csrf_token(client, path="/login"):
    response = client.get(path)
    assert response.status_code == 200
    with client.session_transaction() as session:
        return session["_csrf_token"]


def register(client, username="alice", email="alice@example.com",
             password=PASSWORD, confirm=None, extra=None):
    data = {
        "csrf_token": csrf_token(client, "/register"),
        "username": username,
        "email": email,
        "password": password,
        "confirm_password": password if confirm is None else confirm,
    }
    if extra:
        data.update(extra)
    return client.post("/register", data=data)


def login(client, identifier="alice", password=PASSWORD):
    return client.post(
        "/login",
        data={
            "csrf_token": csrf_token(client, "/login"),
            "identifier": identifier,
            "password": password,
        },
    )


def logout(client, path="/dashboard"):
    return client.post(
        "/logout", data={"csrf_token": csrf_token(client, path)}
    )


def test_registration_login_logout_round_trip(client, app):
    assert register(client).status_code == 302

    user = one(app, "SELECT * FROM users WHERE username = 'alice'")
    assert user is not None
    assert user["password_hash"] != PASSWORD

    assert login(client).status_code == 302
    assert client.get("/dashboard").status_code == 200

    response = logout(client)
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
    assert client.get("/dashboard").status_code == 302
    with client.session_transaction() as session:
        assert "user_id" not in session


def test_registration_normalises_whitespace_and_email_case(client, app):
    response = register(
        client, username="  Alice  ", email="  ALICE@Example.COM  "
    )
    assert response.status_code == 302
    user = one(app, "SELECT * FROM users WHERE username = 'Alice'")
    assert user["email"] == "alice@example.com"


def test_username_uniqueness_is_case_insensitive(client, app):
    make_user(app, username="alice")
    response = register(client, username="ALICE", email="other@example.com")
    assert response.status_code == 200
    assert b"already registered" in response.data
    assert count(app, "SELECT COUNT(*) FROM users") == 1


def test_email_uniqueness_is_case_insensitive(client, app):
    make_user(app, username="alice", email="alice@example.com")
    response = register(
        client, username="bob", email="ALICE@EXAMPLE.COM"
    )
    assert response.status_code == 200
    assert b"already registered" in response.data


def test_registration_enforces_password_length_bounds(client, app):
    response = register(client, password="x" * 129, confirm="x" * 129)
    assert response.status_code == 200
    assert b"Password is too long" in response.data
    assert count(app, "SELECT COUNT(*) FROM users") == 0

    response = register(client, password="12345678", confirm="12345678")
    assert response.status_code == 302
    assert count(app, "SELECT COUNT(*) FROM users") == 1


def test_registration_rejects_reserved_special_usernames(client, app):
    for username in ("..", ".", "../etc", "a b", "üser"):
        response = register(
            client, username=username, email=f"x{abs(hash(username))}@e.com"
        )
        assert response.status_code == 200, username
        assert count(app, "SELECT COUNT(*) FROM users") == 0


def test_session_cookie_is_hardened(client, app):
    make_user(app)
    response = login(client)
    assert response.status_code == 302
    cookie = response.headers.get("Set-Cookie", "")
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie
    assert "Expires=" in cookie


def test_login_with_empty_credentials_is_rejected(client, app):
    response = login(client, identifier="", password="")
    assert response.status_code == 200
    assert b"Invalid username/email or password" in response.data
    attempts = login_attempts(app)
    assert len(attempts) == 1
    assert attempts[0]["success"] == 0
    assert attempts[0]["username_attempted"] == "unknown"


def test_login_records_client_metadata(client, app):
    make_user(app)
    client.post(
        "/login",
        data={"csrf_token": csrf_token(client), "identifier": "alice",
              "password": "wrong"},
        environ_overrides={
            "REMOTE_ADDR": "203.0.113.10",
            "HTTP_USER_AGENT": "Stage8-Agent/1.0",
        },
    )
    attempt = login_attempts(app)[-1]
    assert attempt["ip_address"] == "203.0.113.10"
    assert attempt["success"] == 0
    assert attempt["user_agent"]


def test_disabled_user_active_session_is_invalidated(client, app):
    admin_id = make_user(app, username="root", role="admin")
    target_id = make_user(app, username="bob")
    sign_in(client, target_id)
    assert client.get("/dashboard").status_code == 200

    admin_client = app.test_client()
    sign_in(admin_client, admin_id)
    response = api_patch(
        admin_client, f"/api/admin/users/{target_id}", {"is_active": False}
    )
    assert response.status_code == 200

    assert client.get("/dashboard").status_code == 302
    with client.session_transaction() as session:
        assert "user_id" not in session
    assert client.get("/api/shares").status_code == 401


def test_deleted_user_session_is_cleared(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    assert client.get("/dashboard").status_code == 200

    connection = database.connect(app.config["DATABASE"])
    try:
        connection.execute("DELETE FROM users WHERE id = ?", (user_id,))
        connection.commit()
    finally:
        connection.close()

    assert client.get("/dashboard").status_code == 302
    with client.session_transaction() as session:
        assert "user_id" not in session


def test_logout_requires_csrf(client, app):
    make_user(app)
    login(client)
    response = client.post("/logout", data={})
    assert response.status_code == 400
    assert client.get("/dashboard").status_code == 200


def test_admin_pages_and_apis_enforce_roles(client, app):
    user_id = make_user(app, username="bob")
    sign_in(client, user_id)

    for path in ("/admin", "/admin/users", "/admin/users/1"):
        assert client.get(path).status_code == 403, path

    for path in ("/api/admin/overview", "/api/admin/users",
                 "/api/admin/users/1"):
        assert client.get(path).status_code == 403, path

    admin_id = make_user(app, username="root", role="admin")
    sign_in(client, admin_id)
    for path in ("/admin", "/admin/users", f"/admin/users/{user_id}"):
        assert client.get(path).status_code == 200, path


def test_unauthenticated_access_contract(client, app):
    for path in ("/dashboard", "/files", "/recycle-bin", "/shares"):
        response = client.get(path)
        assert response.status_code == 302, path
        assert "/login" in response.headers["Location"], path

    for path in ("/admin", "/admin/users"):
        response = client.get(path)
        assert response.status_code == 302, path

    for path in ("/api/admin/overview", "/api/shares", "/api/recycle-bin",
                 "/api/files/active"):
        response = client.get(path)
        assert response.status_code == 401, path
        assert response.is_json, path


def test_owner_isolation_for_existing_routes(client, app):
    owner_id = make_user(app, username="owner")
    other_id = make_user(app, username="other")
    file_id, _, _ = insert_file(app, owner_id)

    sign_in(client, other_id)
    for path in (f"/files/{file_id}", f"/files/{file_id}/download"):
        assert client.get(path).status_code == 404, path
    for path in (f"/api/files/{file_id}/versions",):
        assert client.get(path).status_code == 404, path
    assert client.get("/files").status_code == 200


def test_mutating_endpoints_reject_missing_csrf(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    response = client.post(
        "/api/shares",
        json={"file_id": 1, "expires_at": "2099-01-01T00:00:00Z"},
    )
    assert response.status_code == 400
    assert response.is_json
    assert audit_entries(app) == []


def test_unknown_routes_and_methods(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    assert client.get("/definitely-not-a-route").status_code == 404
    response = client.delete(
        "/api/shares", headers={"X-CSRF-Token": CSRF_TOKEN}
    )
    assert response.status_code == 405
    assert client.get("/api/shares/1/revoke").status_code == 405
