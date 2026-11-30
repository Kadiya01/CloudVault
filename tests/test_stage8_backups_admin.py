"""Stage 8: backups, admin metrics, security logging and malformed input."""

import json

from app import database

from stage8_helpers import (
    CSRF_TOKEN,
    all_rows,
    api_patch,
    api_post,
    audit_entries,
    backup_dir,
    count,
    form_post,
    insert_file,
    insert_share,
    iso,
    make_user,
    one,
    physical_path,
    sign_in,
    upload,
)


def admin_sign_in(client, app):
    admin_id = make_user(
        app, username="root", email="root@example.com", role="admin"
    )
    sign_in(client, admin_id)
    return admin_id


def test_overview_aggregates_users_files_shares_and_backups(client, app):
    admin_id = admin_sign_in(client, app)
    alice_id = make_user(app, username="alice")
    make_user(app, username="bob", is_active=0)

    sign_in(client, alice_id)
    _, active_file = upload(
        client, app, alice_id, "active.txt", b"12345"
    )
    assert active_file is not None
    sign_in(client, admin_id)
    deleted_id, _, _ = insert_file(
        app, alice_id, "deleted.txt", b"abc", status="deleted",
        deleted_at=iso(days=-1),
    )

    insert_share(app, alice_id, active_file["id"])
    insert_share(app, alice_id, active_file["id"], revoked=1)
    insert_share(
        app, alice_id, active_file["id"], created_at=iso(days=-2),
        expires_at=iso(days=-1),
    )
    insert_share(app, alice_id, deleted_id)

    connection = database.connect(app.config["DATABASE"])
    try:
        connection.execute(
            "INSERT INTO login_attempts (username_attempted, success, "
            "attempted_at) VALUES ('ghost', 0, ?)", (iso(days=-2),)
        )
        connection.execute(
            "INSERT INTO login_attempts (username_attempted, success, "
            "attempted_at) VALUES ('ghost', 0, ?)", (iso(seconds=-60),)
        )
        connection.commit()
    finally:
        connection.close()

    body = client.get("/api/admin/overview").get_json()["data"]
    assert body["users"] == {
        "total": 3, "active": 2, "disabled": 1, "admins": 1,
    }
    assert body["files"] == {
        "active": 1, "deleted": 1, "storage_used_bytes": 8,
    }
    assert body["shares"] == {
        "active": 1, "expired": 1, "revoked": 1, "unavailable": 1,
    }
    assert body["backups"] == {
        "total": 1, "verified": 1, "damaged": 0, "missing": 0,
    }
    assert body["security"]["recent_failed_logins"] == 1


def test_overview_reports_damaged_and_missing_backups(client, app):
    admin_id = admin_sign_in(client, app)
    _, row = upload(client, app, admin_id, "notes.txt", b"original")
    version = one(
        app, "SELECT * FROM file_versions WHERE file_id = ?", (row["id"],)
    )
    backup = (
        backup_dir(app, admin_id, row["id"])
        / version["backup_path"].split("/")[-1]
    )

    backup.write_bytes(b"tampered")
    backups = client.get("/api/admin/overview").get_json()["data"]["backups"]
    assert backups == {
        "total": 1, "verified": 0, "damaged": 1, "missing": 0,
    }

    backup.unlink()
    backups = client.get("/api/admin/overview").get_json()["data"]["backups"]
    assert backups == {
        "total": 1, "verified": 0, "damaged": 0, "missing": 1,
    }


def test_overview_counts_recent_failed_login_attempts(client, app):
    admin_sign_in(client, app)
    connection = database.connect(app.config["DATABASE"])
    try:
        connection.execute(
            "INSERT INTO login_attempts (username_attempted, success, "
            "attempted_at) VALUES ('old', 0, ?)", (iso(days=-2),)
        )
        connection.execute(
            "INSERT INTO login_attempts (username_attempted, success, "
            "attempted_at) VALUES ('ok', 1, ?)", (iso(days=-1),)
        )
        connection.commit()
    finally:
        connection.close()

    assert client.get(
        "/api/admin/overview"
    ).get_json()["data"]["security"]["recent_failed_logins"] == 0

    connection = database.connect(app.config["DATABASE"])
    try:
        connection.execute(
            "INSERT INTO login_attempts (username_attempted, success, "
            "attempted_at) VALUES ('recent', 0, ?)", (iso(seconds=-60),)
        )
        connection.commit()
    finally:
        connection.close()

    assert client.get(
        "/api/admin/overview"
    ).get_json()["data"]["security"]["recent_failed_logins"] == 1


def test_admin_user_directory_search_filters_and_pagination(client, app):
    admin_sign_in(client, app)
    make_user(app, username="alice", email="alice@example.com")
    make_user(app, username="bob", email="bob@example.com", is_active=0)
    make_user(app, username="carol", email="carol@example.com", role="admin")

    body = client.get("/api/admin/users").get_json()["data"]
    assert body["pagination"] == {
        "page": 1, "per_page": 20, "total": 4, "pages": 1,
    }
    assert len(body["users"]) == 4
    assert "password_hash" not in body["users"][0]

    assert client.get(
        "/api/admin/users?search=ALICE"
    ).get_json()["data"]["pagination"]["total"] == 1
    assert client.get(
        "/api/admin/users?status=disabled"
    ).get_json()["data"]["users"][0]["username"] == "bob"
    assert client.get(
        "/api/admin/users?role=admin"
    ).get_json()["data"]["pagination"]["total"] == 2

    page = client.get(
        "/api/admin/users?per_page=1&page=2"
    ).get_json()["data"]
    assert page["pagination"]["pages"] == 4
    assert len(page["users"]) == 1

    capped = client.get(
        "/api/admin/users?per_page=1000"
    ).get_json()["data"]["pagination"]
    assert capped["per_page"] == 100

    empty = client.get(
        "/api/admin/users?page=99"
    ).get_json()["data"]
    assert empty["users"] == []
    assert empty["pagination"]["pages"] == 1


def test_admin_directory_rejects_invalid_query_parameters(client, app):
    admin_sign_in(client, app)
    for query in (
        "page=abc", "page=0", "per_page=abc", "per_page=0",
        "status=unknown", "role=superuser",
    ):
        response = client.get(f"/api/admin/users?{query}")
        assert response.status_code == 400, query
        assert response.is_json, query


def test_admin_mutations_reject_malformed_bodies(client, app):
    admin_sign_in(client, app)
    target_id = make_user(app, username="bob")

    assert api_post(client, "/api/admin/users", []).status_code == 400
    assert api_post(client, "/api/admin/users", "text").status_code == 400
    assert client.post(
        "/api/admin/users",
        data="{broken",
        content_type="application/json",
        headers={"X-CSRF-Token": CSRF_TOKEN},
    ).status_code == 400

    assert api_patch(
        client, f"/api/admin/users/{target_id}", ["not-an-object"]
    ).status_code == 400
    assert api_patch(
        client, f"/api/admin/users/{target_id}", {}
    ).status_code == 400
    assert api_patch(
        client, f"/api/admin/users/{target_id}", {"email": "x@y.com"}
    ).status_code == 400
    assert api_patch(
        client, "/api/admin/users/99999", {"role": "user"}
    ).status_code == 404
    assert client.get(
        f"/api/admin/users/{target_id}"
    ).status_code == 200


def test_admin_audit_records_actor_target_values_and_ip(client, app):
    admin_id = admin_sign_in(client, app)
    target_id = make_user(app, username="bob")

    response = api_patch(
        client,
        f"/api/admin/users/{target_id}",
        {"role": "admin", "quota_bytes": 4096},
        environ_base={"REMOTE_ADDR": "198.51.100.7"},
    )
    assert response.status_code == 200

    entries = all_rows(
        app,
        "SELECT * FROM activity_logs WHERE entity_id = ? ORDER BY id",
        (target_id,),
    )
    assert len(entries) == 2
    assert {entry["action"] for entry in entries} == {
        "admin_user_role_changed", "admin_user_quota_changed",
    }
    for entry in entries:
        assert entry["user_id"] == admin_id
        assert entry["entity_type"] == "user"
        assert entry["ip_address"] == "198.51.100.7"
        details = json.loads(entry["details"])
        assert details["username"] == "bob"
        assert "before" in details and "after" in details


def test_admin_responses_never_expose_password_hashes(client, app):
    admin_sign_in(client, app)
    create = api_post(
        client,
        "/api/admin/users",
        {
            "username": "newuser",
            "email": "newuser@example.com",
            "password": "Password123!",
        },
    )
    assert create.status_code == 201
    assert "password" not in create.get_data(as_text=True).lower()

    body = client.get("/api/admin/users").get_data(as_text=True)
    assert "password_hash" not in body
    detail = client.get("/api/admin/users/1").get_data(as_text=True)
    assert "password_hash" not in detail and "scrypt" not in detail


def test_database_state_stays_consistent_after_mixed_operations(client, app):
    user_id = make_user(app)
    folder_id = None
    sign_in(client, user_id)

    form_post(client, "/folders", name="Mixed")
    folder = one(app, "SELECT * FROM folders WHERE name = 'Mixed'")
    form_post(client, "/tags", name="keep")
    tag = one(app, "SELECT * FROM tags WHERE name = 'keep'")

    _, first = upload(client, app, user_id, "first.txt", b"12345", folder["id"])
    _, second = upload(client, app, user_id, "second.txt", b"abc")
    form_post(client, f"/files/{first['id']}/tags", tag_id=tag["id"])
    _, token = insert_share(app, user_id, first["id"])

    form_post(client, f"/files/{first['id']}/delete")
    form_post(client, f"/files/{second['id']}/delete")
    response = api_post(
        client, f"/api/recycle-bin/files/{first['id']}/delete", payload=None
    )
    assert response.status_code == 200

    assert one(app, "SELECT id FROM files WHERE id = ?", (first["id"],)) is None
    assert count(
        app, "SELECT COUNT(*) FROM shares WHERE token = ?", (token,)
    ) == 0
    assert count(
        app, "SELECT COUNT(*) FROM file_tags WHERE file_id = ?",
        (first["id"],),
    ) == 0
    assert count(
        app, "SELECT COUNT(*) FROM file_versions WHERE file_id = ?",
        (first["id"],),
    ) == 0
    assert one(app, "SELECT id FROM files WHERE id = ?", (second["id"],))
    assert count(app, "SELECT COUNT(*) FROM tags WHERE id = ?",
                 (tag["id"],)) == 1

    used = one(app, "SELECT used_bytes FROM users WHERE id = ?", (user_id,))
    expected = one(
        app,
        "SELECT COALESCE(SUM(size_bytes), 0) FROM files WHERE user_id = ?",
        (user_id,),
    )[0]
    assert used["used_bytes"] == expected == 3


def test_missing_physical_file_is_consistent_in_lists(client, app):
    user_id = make_user(app)
    file_id, stored, path = insert_file(app, user_id, "gone.txt", b"x")
    _, token = insert_share(app, user_id, file_id)
    path.unlink()

    sign_in(client, user_id)
    versions_body = client.get(f"/api/files/{file_id}/versions").get_json()
    assert versions_body["versions"][0]["checksum_status"] == "missing"
    assert versions_body["versions"][0]["backup_status"] == "missing"

    shares_body = client.get("/api/shares").get_json()
    assert shares_body["shares"][0]["is_unavailable"] is True
    assert client.get(f"/api/s/{token}").status_code == 404
