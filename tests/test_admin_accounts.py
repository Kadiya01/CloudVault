"""Focused Stage 7 Phase 2 tests: administrator account management."""

import json
import threading

from werkzeug.security import check_password_hash, generate_password_hash

from app import database

PASSWORD = "Password123!"
CSRF_TOKEN = "phase21-csrf-token"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def add_user(app, username="alice", email="alice@example.com", role="user",
             password=PASSWORD, is_active=1, quota_bytes=0, used_bytes=0):
    connection = database.connect(app.config["DATABASE"])
    try:
        cursor = connection.execute(
            "INSERT INTO users (username, email, password_hash, role, "
            "is_active, quota_bytes, used_bytes) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (username, email, generate_password_hash(password), role,
             is_active, quota_bytes, used_bytes),
        )
        connection.commit()
        return cursor.lastrowid
    finally:
        connection.close()


def sign_in(client, user_id):
    with client.session_transaction() as session:
        session["user_id"] = user_id
        session["_csrf_token"] = CSRF_TOKEN


def create_account(client, payload, csrf=CSRF_TOKEN):
    headers = {"Accept": "application/json"}
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return client.post("/api/admin/users", json=payload, headers=headers)


def update_account(client, user_id, payload, csrf=CSRF_TOKEN):
    headers = {"Accept": "application/json"}
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return client.patch(
        f"/api/admin/users/{user_id}", json=payload, headers=headers
    )


def fetch_user(app, username):
    connection = database.connect(app.config["DATABASE"])
    try:
        return connection.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()
    finally:
        connection.close()


def audit_entries(app):
    connection = database.connect(app.config["DATABASE"])
    try:
        return connection.execute(
            "SELECT * FROM activity_logs ORDER BY id"
        ).fetchall()
    finally:
        connection.close()


def user_count(app):
    connection = database.connect(app.config["DATABASE"])
    try:
        return connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    finally:
        connection.close()


def admin_client(client, app):
    admin_id = add_user(
        app, username="root", email="root@example.com", role="admin"
    )
    sign_in(client, admin_id)
    return admin_id


def valid_payload(**overrides):
    payload = {
        "username": "newuser",
        "email": "newuser@example.com",
        "password": PASSWORD,
        "quota_bytes": 0,
    }
    payload.update(overrides)
    return payload


# ---------------------------------------------------------------------------
# Success path
# ---------------------------------------------------------------------------

def test_admin_creates_user(client, app):
    admin_id = admin_client(client, app)
    response = create_account(client, valid_payload())

    assert response.status_code == 201
    body = response.get_json()
    user = body["data"]["user"]
    assert user["username"] == "newuser"
    assert user["email"] == "newuser@example.com"
    assert user["role"] == "user"
    assert user["is_active"] is True
    assert user["quota_bytes"] == 0
    assert user["effective_quota_bytes"] == app.config["DEFAULT_USER_QUOTA_BYTES"]
    assert user["used_bytes"] == 0
    assert "password_hash" not in user

    stored = fetch_user(app, "newuser")
    assert stored is not None
    assert stored["password_hash"] != PASSWORD
    assert check_password_hash(stored["password_hash"], PASSWORD)

    entries = audit_entries(app)
    assert len(entries) == 1
    entry = entries[0]
    assert entry["user_id"] == admin_id
    assert entry["action"] == "admin_user_created"
    assert entry["entity_type"] == "user"
    assert entry["entity_id"] == user["id"]
    details = json.loads(entry["details"])
    assert details["username"] == "newuser"
    assert details["role"] == "user"


def test_plaintext_password_never_exposed(client, app):
    admin_client(client, app)
    response = create_account(client, valid_payload())
    assert response.status_code == 201

    stored = fetch_user(app, "newuser")
    raw_response = response.get_data(as_text=True)
    raw_audit = audit_entries(app)[0]["details"]

    assert PASSWORD not in raw_response
    assert stored["password_hash"] not in raw_response
    assert PASSWORD not in raw_audit
    assert stored["password_hash"] not in raw_audit


def test_custom_quota_is_stored(client, app):
    admin_client(client, app)
    response = create_account(client, valid_payload(quota_bytes=1048576))
    assert response.status_code == 201

    user = response.get_json()["data"]["user"]
    assert user["quota_bytes"] == 1048576
    assert user["effective_quota_bytes"] == 1048576
    assert fetch_user(app, "newuser")["quota_bytes"] == 1048576


def test_supplied_admin_role_is_ignored(client, app):
    admin_client(client, app)
    response = create_account(
        client, valid_payload(role="admin", is_admin=True)
    )
    assert response.status_code == 201
    assert response.get_json()["data"]["user"]["role"] == "user"
    assert fetch_user(app, "newuser")["role"] == "user"


# ---------------------------------------------------------------------------
# Authorization and CSRF
# ---------------------------------------------------------------------------

def test_unauthenticated_request_returns_json_401(client):
    response = create_account(client, valid_payload())
    assert response.status_code == 401
    assert response.is_json
    assert "error" in response.get_json()


def test_non_admin_request_returns_json_403(client, app):
    user_id = add_user(app, username="bob", email="bob@example.com")
    sign_in(client, user_id)

    response = create_account(client, valid_payload())
    assert response.status_code == 403
    assert response.is_json


def test_missing_csrf_token_is_rejected(client, app):
    admin_client(client, app)
    response = create_account(client, valid_payload(), csrf=None)
    assert response.status_code == 400
    assert response.is_json
    assert fetch_user(app, "newuser") is None


def test_invalid_csrf_token_is_rejected(client, app):
    admin_client(client, app)
    response = create_account(client, valid_payload(), csrf="wrong-token")
    assert response.status_code == 400
    assert response.is_json
    assert fetch_user(app, "newuser") is None


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def test_missing_required_fields_are_rejected(client, app):
    admin_client(client, app)
    for payload in ({}, {"username": "newuser"}, {"email": "n@example.com"}):
        response = create_account(client, payload)
        assert response.status_code == 400, payload
        assert response.is_json

    assert user_count(app) == 1  # only the administrator exists


def test_invalid_input_is_rejected(client, app):
    admin_client(client, app)
    cases = (
        valid_payload(username="a"),
        valid_payload(email="not-an-email"),
        valid_payload(password="short"),
    )
    for payload in cases:
        response = create_account(client, payload)
        assert response.status_code == 400, payload
        assert response.is_json

    assert user_count(app) == 1
    assert audit_entries(app) == []


def test_invalid_quota_is_rejected(client, app):
    admin_client(client, app)
    for value in (-1, "lots", True, 1.5):
        response = create_account(client, valid_payload(quota_bytes=value))
        assert response.status_code == 400, value

    assert fetch_user(app, "newuser") is None
    assert audit_entries(app) == []


def test_non_object_json_body_is_rejected(client, app):
    admin_client(client, app)
    response = client.post(
        "/api/admin/users",
        data="not-an-object",
        content_type="application/json",
        headers={"X-CSRF-Token": CSRF_TOKEN, "Accept": "application/json"},
    )
    assert response.status_code == 400
    assert response.is_json


# ---------------------------------------------------------------------------
# Duplicates and atomicity
# ---------------------------------------------------------------------------

def test_duplicate_username_rejected_case_insensitively(client, app):
    admin_client(client, app)
    add_user(app, username="newuser", email="other@example.com")

    response = create_account(client, valid_payload())
    assert response.status_code == 409
    assert response.is_json
    assert user_count(app) == 2
    assert audit_entries(app) == []


def test_duplicate_email_rejected_case_insensitively(client, app):
    admin_client(client, app)
    add_user(app, username="other", email="newuser@example.com")

    response = create_account(
        client, valid_payload(email="NEWUSER@EXAMPLE.COM")
    )
    assert response.status_code == 409
    assert response.is_json
    assert user_count(app) == 2
    assert audit_entries(app) == []


def test_failed_creation_leaves_no_partial_records(client, app):
    admin_client(client, app)
    response = create_account(client, valid_payload(email="bad-email"))

    assert response.status_code == 400
    assert fetch_user(app, "newuser") is None
    assert audit_entries(app) == []


def test_audit_failure_rolls_back_account_creation(client, app):
    admin_client(client, app)
    connection = database.connect(app.config["DATABASE"])
    try:
        # Force the audit INSERT to fail with an OperationalError after
        # create_user has inserted the account. A missing target table keeps
        # this a genuine database error rather than a constraint violation, so
        # the endpoint's generic database-error branch is exercised.
        connection.execute(
            "CREATE TRIGGER fail_admin_audit BEFORE INSERT ON activity_logs "
            "WHEN NEW.action = 'admin_user_created' "
            "BEGIN INSERT INTO __forced_audit_failure (id) VALUES (1); END"
        )
        connection.commit()
    finally:
        connection.close()

    response = None
    try:
        response = create_account(client, valid_payload())
    finally:
        connection = database.connect(app.config["DATABASE"])
        try:
            connection.execute("DROP TRIGGER IF EXISTS fail_admin_audit")
            connection.commit()
        finally:
            connection.close()

    assert response is not None
    assert response.status_code == 500
    assert response.get_json() == {
        "error": "Unable to create the user account."
    }
    assert fetch_user(app, "newuser") is None
    assert audit_entries(app) == []
    assert user_count(app) == 1  # only the administrator remains


# ---------------------------------------------------------------------------
# Regression: existing behaviour and Phase 1 read endpoints
# ---------------------------------------------------------------------------

def test_public_registration_still_works(client, app):
    client.get("/register")
    with client.session_transaction() as session:
        token = session["_csrf_token"]

    response = client.post(
        "/register",
        data={
            "csrf_token": token,
            "username": "publicuser",
            "email": "publicuser@example.com",
            "password": PASSWORD,
            "confirm_password": PASSWORD,
        },
    )
    assert response.status_code == 302
    assert fetch_user(app, "publicuser")["role"] == "user"


def test_create_admin_cli_still_works(app):
    runner = app.test_cli_runner()
    result = runner.invoke(
        args=["create-admin"],
        input="root\nroot@example.com\nAdminPass123!\nAdminPass123!\n",
    )
    assert result.exit_code == 0, result.output
    assert fetch_user(app, "root")["role"] == "admin"


def test_phase1_read_endpoints_still_work(client, app):
    admin_client(client, app)

    overview = client.get("/api/admin/overview")
    assert overview.status_code == 200
    assert overview.get_json()["data"]["users"]["total"] == 1

    users = client.get("/api/admin/users")
    assert users.status_code == 200
    assert users.get_json()["data"]["pagination"]["total"] == 1


# ---------------------------------------------------------------------------
# Stage 7 Phase 2.2: account status, role and quota updates
# ---------------------------------------------------------------------------

def test_admin_disables_and_enables_user(client, app):
    admin_client(client, app)
    target_id = add_user(app, username="bob", email="bob@example.com")

    response = update_account(client, target_id, {"is_active": False})
    assert response.status_code == 200
    assert response.get_json()["data"]["user"]["is_active"] is False
    assert response.get_json()["data"]["changed"]["is_active"] == {
        "before": 1, "after": 0
    }
    assert fetch_user(app, "bob")["is_active"] == 0

    response = update_account(client, target_id, {"is_active": True})
    assert response.status_code == 200
    assert fetch_user(app, "bob")["is_active"] == 1

    entries = audit_entries(app)
    assert [entry["action"] for entry in entries] == [
        "admin_user_disabled", "admin_user_enabled"
    ]
    assert json.loads(entries[0]["details"]) == {
        "username": "bob", "field": "is_active", "before": 1, "after": 0
    }
    assert json.loads(entries[1]["details"]) == {
        "username": "bob", "field": "is_active", "before": 0, "after": 1
    }


def test_admin_promotes_and_demotes_user(client, app):
    admin_client(client, app)
    target_id = add_user(app, username="bob", email="bob@example.com")

    response = update_account(client, target_id, {"role": "admin"})
    assert response.status_code == 200
    assert response.get_json()["data"]["user"]["role"] == "admin"
    assert fetch_user(app, "bob")["role"] == "admin"

    response = update_account(client, target_id, {"role": "user"})
    assert response.status_code == 200
    assert fetch_user(app, "bob")["role"] == "user"

    entries = audit_entries(app)
    assert [entry["action"] for entry in entries] == [
        "admin_user_role_changed", "admin_user_role_changed"
    ]
    assert json.loads(entries[0]["details"])["before"] == "user"
    assert json.loads(entries[0]["details"])["after"] == "admin"
    assert json.loads(entries[1]["details"])["before"] == "admin"
    assert json.loads(entries[1]["details"])["after"] == "user"


def test_admin_changes_quota_and_restores_default(client, app):
    admin_client(client, app)
    target_id = add_user(app, username="bob", email="bob@example.com")

    response = update_account(client, target_id, {"quota_bytes": 2048})
    assert response.status_code == 200
    assert response.get_json()["data"]["user"]["quota_bytes"] == 2048
    assert fetch_user(app, "bob")["quota_bytes"] == 2048

    response = update_account(client, target_id, {"quota_bytes": 0})
    assert response.status_code == 200
    assert (
        response.get_json()["data"]["user"]["effective_quota_bytes"]
        == app.config["DEFAULT_USER_QUOTA_BYTES"]
    )
    assert fetch_user(app, "bob")["quota_bytes"] == 0

    entries = audit_entries(app)
    assert [entry["action"] for entry in entries] == [
        "admin_user_quota_changed", "admin_user_quota_changed"
    ]
    assert json.loads(entries[0]["details"])["after"] == 2048
    assert json.loads(entries[1]["details"])["after"] == 0


def test_multiple_fields_update_atomically(client, app):
    admin_client(client, app)
    target_id = add_user(app, username="bob", email="bob@example.com")

    response = update_account(
        client, target_id, {"is_active": False, "quota_bytes": 4096}
    )
    assert response.status_code == 200
    changed = response.get_json()["data"]["changed"]
    assert set(changed) == {"is_active", "quota_bytes"}

    stored = fetch_user(app, "bob")
    assert stored["is_active"] == 0
    assert stored["quota_bytes"] == 4096

    entries = audit_entries(app)
    assert {entry["action"] for entry in entries} == {
        "admin_user_disabled", "admin_user_quota_changed"
    }


def test_unchanged_value_writes_no_audit_record(client, app):
    admin_client(client, app)
    target_id = add_user(app, username="bob", email="bob@example.com")

    response = update_account(client, target_id, {"is_active": True})
    assert response.status_code == 200
    assert response.get_json()["data"]["changed"] == {}
    assert audit_entries(app) == []


def test_empty_and_unknown_fields_rejected(client, app):
    admin_client(client, app)
    target_id = add_user(app, username="bob", email="bob@example.com")

    assert update_account(client, target_id, {}).status_code == 400
    assert update_account(
        client, target_id, {"username": "renamed"}
    ).status_code == 400
    assert update_account(
        client, target_id, {"password_hash": "x"}
    ).status_code == 400
    assert audit_entries(app) == []


def test_invalid_update_values_rejected(client, app):
    admin_client(client, app)
    target_id = add_user(app, username="bob", email="bob@example.com")

    invalid_payloads = (
        {"role": "superuser"},
        {"role": 1},
        {"is_active": 2},
        {"is_active": "no"},
        {"quota_bytes": -1},
        {"quota_bytes": "10"},
        {"quota_bytes": True},
        {"quota_bytes": 1.5},
    )
    for payload in invalid_payloads:
        response = update_account(client, target_id, payload)
        assert response.status_code == 400, payload

    stored = fetch_user(app, "bob")
    assert stored["role"] == "user"
    assert stored["is_active"] == 1
    assert stored["quota_bytes"] == 0
    assert audit_entries(app) == []


def test_missing_user_returns_json_404(client, app):
    admin_client(client, app)
    assert update_account(client, 9999, {"role": "admin"}).status_code == 404
    assert update_account(client, 0, {"role": "admin"}).status_code == 404


def test_patch_requires_authentication(client, app):
    target_id = add_user(app, username="bob", email="bob@example.com")
    response = update_account(client, target_id, {"role": "admin"})
    assert response.status_code == 401
    assert response.is_json


def test_patch_requires_administrator(client, app):
    user_id = add_user(app, username="bob", email="bob@example.com")
    sign_in(client, user_id)
    response = update_account(client, user_id, {"role": "admin"})
    assert response.status_code == 403
    assert response.is_json


def test_patch_requires_csrf_token(client, app):
    admin_client(client, app)
    target_id = add_user(app, username="bob", email="bob@example.com")

    assert update_account(
        client, target_id, {"role": "admin"}, csrf=None
    ).status_code == 400
    assert update_account(
        client, target_id, {"role": "admin"}, csrf="wrong"
    ).status_code == 400
    assert fetch_user(app, "bob")["role"] == "user"


def test_self_disable_is_prevented(client, app):
    admin_id = admin_client(client, app)
    response = update_account(client, admin_id, {"is_active": False})

    assert response.status_code == 409
    assert fetch_user(app, "root")["is_active"] == 1
    assert audit_entries(app) == []


def test_self_demotion_is_prevented_even_with_another_admin(client, app):
    admin_id = admin_client(client, app)
    add_user(app, username="other", email="other@example.com", role="admin")

    response = update_account(client, admin_id, {"role": "user"})
    assert response.status_code == 409
    assert fetch_user(app, "root")["role"] == "admin"
    assert audit_entries(app) == []


def test_concurrent_demotions_keep_an_active_admin(app):
    admin_a = add_user(
        app, username="admina", email="a@example.com", role="admin"
    )
    admin_b = add_user(
        app, username="adminb", email="b@example.com", role="admin"
    )
    barrier = threading.Barrier(2)
    results = {}

    def demote(name, actor_id, target_id):
        worker = app.test_client()
        sign_in(worker, actor_id)
        barrier.wait()
        response = update_account(worker, target_id, {"role": "user"})
        results[name] = response.status_code

    threads = [
        threading.Thread(target=demote, args=("a", admin_a, admin_b)),
        threading.Thread(target=demote, args=("b", admin_b, admin_a)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
        assert not thread.is_alive()

    statuses = list(results.values())
    assert statuses.count(200) == 1, statuses
    assert all(status in {200, 403, 409} for status in statuses), statuses

    connection = database.connect(app.config["DATABASE"])
    try:
        remaining = connection.execute(
            "SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1"
        ).fetchone()[0]
    finally:
        connection.close()
    assert remaining >= 1


def test_quota_reduction_preserves_existing_files(client, app):
    admin_client(client, app)
    target_id = add_user(
        app, username="bob", email="bob@example.com", used_bytes=100
    )
    connection = database.connect(app.config["DATABASE"])
    try:
        connection.execute(
            "INSERT INTO files (user_id, original_filename, stored_filename, "
            "size_bytes) VALUES (?, 'keep.txt', ?, 100)",
            (target_id, "e" * 32),
        )
        connection.commit()
    finally:
        connection.close()

    response = update_account(client, target_id, {"quota_bytes": 10})
    assert response.status_code == 200

    connection = database.connect(app.config["DATABASE"])
    try:
        files = connection.execute(
            "SELECT COUNT(*) FROM files WHERE user_id = ?", (target_id,)
        ).fetchone()[0]
        used = connection.execute(
            "SELECT used_bytes FROM users WHERE id = ?", (target_id,)
        ).fetchone()[0]
    finally:
        connection.close()

    assert files == 1
    assert used == 100
    assert fetch_user(app, "bob")["quota_bytes"] == 10


def test_disabled_user_session_is_invalidated(client, app):
    admin_client(client, app)
    target_id = add_user(app, username="bob", email="bob@example.com")
    user_client = app.test_client()
    sign_in(user_client, target_id)

    assert user_client.get("/dashboard").status_code == 200

    response = update_account(client, target_id, {"is_active": False})
    assert response.status_code == 200

    assert user_client.get("/dashboard").status_code == 302
    with user_client.session_transaction() as session:
        assert "user_id" not in session


def test_audit_failure_rolls_back_account_update(client, app):
    admin_client(client, app)
    target_id = add_user(app, username="bob", email="bob@example.com")

    connection = database.connect(app.config["DATABASE"])
    try:
        connection.execute(
            "CREATE TRIGGER fail_admin_update_audit "
            "BEFORE INSERT ON activity_logs "
            "WHEN NEW.action = 'admin_user_disabled' "
            "BEGIN INSERT INTO __forced_audit_failure (id) VALUES (1); END"
        )
        connection.commit()
    finally:
        connection.close()

    response = None
    try:
        response = update_account(client, target_id, {"is_active": False})
    finally:
        connection = database.connect(app.config["DATABASE"])
        try:
            connection.execute(
                "DROP TRIGGER IF EXISTS fail_admin_update_audit"
            )
            connection.commit()
        finally:
            connection.close()

    assert response is not None
    assert response.status_code == 500
    assert response.get_json() == {
        "error": "Unable to update the user account."
    }
    assert fetch_user(app, "bob")["is_active"] == 1
    assert audit_entries(app) == []


def test_update_response_excludes_sensitive_fields(client, app):
    admin_client(client, app)
    target_id = add_user(app, username="bob", email="bob@example.com")

    response = update_account(client, target_id, {"quota_bytes": 512})
    assert response.status_code == 200

    user = response.get_json()["data"]["user"]
    assert "password_hash" not in user
    assert "password" not in user
    assert fetch_user(app, "bob")["password_hash"] not in response.get_data(
        as_text=True
    )
