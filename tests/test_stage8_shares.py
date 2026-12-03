"""Stage 8: share creation, expiry, revocation and public downloads."""

import os

import pytest

from app import database

from stage8_helpers import (
    CSRF_TOKEN,
    all_rows,
    api_patch,
    api_post,
    audit_entries,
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


def create_share(client, file_id, expires_at=None):
    return api_post(
        client,
        "/api/shares",
        {"file_id": file_id, "expires_at": expires_at or iso(days=1)},
    )


def test_share_creation_requires_auth_csrf_and_json(client, app):
    user_id = make_user(app)
    file_id, _, _ = insert_file(app, user_id)

    response = client.post(
        "/api/shares", json={"file_id": file_id, "expires_at": iso(days=1)}
    )
    assert response.status_code == 401

    sign_in(client, user_id)
    response = client.post(
        "/api/shares", json={"file_id": file_id, "expires_at": iso(days=1)}
    )
    assert response.status_code == 400
    assert count(app, "SELECT COUNT(*) FROM shares") == 0

    response = api_post(client, "/api/shares", ["not", "an", "object"])
    assert response.status_code == 400

    response = client.post(
        "/api/shares", data="not-json", content_type="application/json",
        headers={"X-CSRF-Token": CSRF_TOKEN},
    )
    assert response.status_code == 400


def test_share_creation_rejects_invalid_targets_and_expiry(client, app):
    user_id = make_user(app, username="owner")
    other_id = make_user(app, username="other")
    own_file, _, _ = insert_file(app, user_id)
    foreign_file, _, _ = insert_file(app, other_id)
    deleted_file, _, _ = insert_file(
        app, user_id, "deleted.txt", b"x", status="deleted",
        deleted_at=iso(days=-1),
    )
    sign_in(client, user_id)

    invalid_payloads = [
        {"file_id": True, "expires_at": iso(days=1)},
        {"file_id": "1", "expires_at": iso(days=1)},
        {"file_id": 0, "expires_at": iso(days=1)},
        {"file_id": -5, "expires_at": iso(days=1)},
        {"file_id": 1.5, "expires_at": iso(days=1)},
        {"file_id": own_file, "expires_at": "not-a-date"},
        {"file_id": own_file, "expires_at": iso(days=-1)},
        {"file_id": own_file, "expires_at": None},
    ]
    for payload in invalid_payloads:
        response = api_post(client, "/api/shares", payload)
        assert response.status_code == 400, payload

    assert create_share(client, foreign_file).status_code == 404
    assert create_share(client, deleted_file).status_code == 404
    assert create_share(client, 99999).status_code == 404
    assert count(app, "SELECT COUNT(*) FROM shares") == 0


def test_share_creation_success_records_audit(client, app):
    user_id = make_user(app)
    file_id, _, _ = insert_file(app, user_id, "shared.txt", b"data")
    sign_in(client, user_id)

    response = create_share(client, file_id)
    assert response.status_code == 201
    body = response.get_json()
    share = body["share"]
    assert share["file_id"] == file_id
    assert share["revoked"] is False
    assert share["is_expired"] is False
    assert len(share["token"]) >= 16
    assert share["expires_at"]

    entries = audit_entries(app, "share_created")
    assert len(entries) == 1
    assert entries[0]["entity_type"] == "share"
    assert entries[0]["entity_id"] == share["id"]
    assert entries[0]["details"] == '{"file_id":' + str(file_id) + "}"

    second = create_share(client, file_id).get_json()["share"]
    assert second["token"] != share["token"]


def test_share_creation_audit_failure_rolls_back(client, app):
    user_id = make_user(app)
    file_id, _, _ = insert_file(app, user_id)
    sign_in(client, user_id)

    connection = database.connect(app.config["DATABASE"])
    try:
        connection.execute(
            "CREATE TRIGGER fail_share_audit "
            "BEFORE INSERT ON activity_logs "
            "WHEN NEW.action = 'share_created' "
            "BEGIN INSERT INTO __forced_failure (id) VALUES (1); END"
        )
        connection.commit()
    finally:
        connection.close()

    app.config["PROPAGATE_EXCEPTIONS"] = False
    try:
        response = create_share(client, file_id)
    finally:
        connection = database.connect(app.config["DATABASE"])
        try:
            connection.execute("DROP TRIGGER IF EXISTS fail_share_audit")
            connection.commit()
        finally:
            connection.close()

    assert response.status_code == 500
    assert count(app, "SELECT COUNT(*) FROM shares") == 0
    assert audit_entries(app, "share_created") == []


def test_share_listing_is_owner_scoped_and_flags_state(client, app):
    owner_id = make_user(app, username="owner")
    other_id = make_user(app, username="other")
    valid_file, _, _ = insert_file(app, owner_id, "valid.txt", b"v")
    revoked_file, _, _ = insert_file(app, owner_id, "revoked.txt", b"r")
    expired_file, _, _ = insert_file(app, owner_id, "expired.txt", b"e")
    deleted_file, _, _ = insert_file(
        app, owner_id, "deleted.txt", b"d", status="deleted",
        deleted_at=iso(days=-1),
    )
    missing_file, _, missing_path = insert_file(
        app, owner_id, "missing.txt", b"m"
    )
    foreign_file, _, _ = insert_file(app, other_id, "foreign.txt", b"f")

    insert_share(app, owner_id, valid_file)
    insert_share(app, owner_id, revoked_file, revoked=1)
    insert_share(app, owner_id, expired_file, created_at=iso(days=-2),
                 expires_at=iso(days=-1))
    insert_share(app, owner_id, deleted_file)
    insert_share(app, owner_id, missing_file)
    insert_share(app, other_id, foreign_file)
    missing_path.unlink()

    sign_in(client, owner_id)
    body = client.get("/api/shares").get_json()
    by_name = {row["original_filename"]: row for row in body["shares"]}
    assert set(by_name) == {
        "valid.txt", "revoked.txt", "expired.txt", "deleted.txt",
        "missing.txt",
    }
    assert by_name["valid.txt"]["revoked"] is False
    assert by_name["valid.txt"]["is_expired"] is False
    assert by_name["valid.txt"]["is_unavailable"] is False
    assert by_name["revoked.txt"]["revoked"] is True
    assert by_name["expired.txt"]["is_expired"] is True
    assert by_name["deleted.txt"]["is_unavailable"] is True
    assert by_name["missing.txt"]["is_unavailable"] is True
    assert "stored_filename" not in by_name["valid.txt"]


def test_public_metadata_and_minimal_disclosure(client, app):
    user_id = make_user(app)
    file_id, _, _ = insert_file(app, user_id, "public.txt", b"0123456789")
    _, token = insert_share(app, user_id, file_id)

    response = client.get(f"/api/s/{token}")
    assert response.status_code == 200
    body = response.get_json()
    assert set(body) == {"file", "share"}
    assert body["file"] == {
        "original_filename": "public.txt",
        "size_bytes": 10,
        "mime_type": "application/octet-stream",
    }
    assert "expires_at" in body["share"]

    text = response.get_data(as_text=True)
    for hidden in ("stored_filename", "user_id", "share_owner_id",
                   "password", "backup_path"):
        assert hidden not in text
    assert token not in text


def test_public_metadata_error_states(client, app):
    user_id = make_user(app)
    file_id, _, _ = insert_file(app, user_id)
    _, token = insert_share(app, user_id, file_id)
    revoked_id, revoked_token = insert_share(
        app, user_id, file_id, revoked=1
    )
    _, expired_token = insert_share(
        app, user_id, file_id, created_at=iso(days=-2),
        expires_at=iso(days=-1),
    )
    deleted_id, _, _ = insert_file(
        app, user_id, "deleted.txt", b"x", status="deleted",
        deleted_at=iso(days=-1),
    )
    _, deleted_token = insert_share(app, user_id, deleted_id)
    missing_id, _, missing_path = insert_file(
        app, user_id, "missing.txt", b"m"
    )
    _, missing_token = insert_share(app, user_id, missing_id)
    missing_path.unlink()

    assert client.get(f"/api/s/{token}").status_code == 200
    assert client.get("/api/s/unknown-token").status_code == 404
    assert client.get("/api/s/short").status_code == 404
    assert client.get(f"/api/s/{revoked_token}").status_code == 410
    assert client.get(f"/api/s/{expired_token}").status_code == 410
    assert client.get(f"/api/s/{deleted_token}").status_code == 404
    assert client.get(f"/api/s/{missing_token}").status_code == 404


def test_public_metadata_rejects_unsafe_stored_names(client, app):
    user_id = make_user(app)
    file_id, stored, _ = insert_file(app, user_id)
    _, token = insert_share(app, user_id, file_id)
    connection = database.connect(app.config["DATABASE"])
    try:
        connection.execute(
            "UPDATE files SET stored_filename = ? WHERE id = ?",
            ("../../outside.txt", file_id),
        )
        connection.commit()
    finally:
        connection.close()

    assert client.get(f"/api/s/{token}").status_code == 404
    assert client.get(f"/s/{token}/download").status_code == 404


def test_public_page_and_download_serves_exact_bytes(client, app):
    user_id = make_user(app)
    file_id, _, _ = insert_file(app, user_id, "public.txt", b"download-me")
    _, token = insert_share(app, user_id, file_id)

    page = client.get(f"/s/{token}")
    assert page.status_code == 200
    assert b"public.txt" in page.data

    response = client.get(f"/s/{token}/download")
    assert response.status_code == 200
    assert response.data == b"download-me"
    assert "attachment" in response.headers["Content-Disposition"]
    assert "public.txt" in response.headers["Content-Disposition"]
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_public_page_errors_for_revoked_expired_and_unknown(client, app):
    user_id = make_user(app)
    file_id, _, _ = insert_file(app, user_id)
    _, revoked = insert_share(app, user_id, file_id, revoked=1)
    _, expired = insert_share(
        app, user_id, file_id, created_at=iso(days=-2),
        expires_at=iso(days=-1),
    )

    assert client.get(f"/s/{revoked}").status_code == 410
    assert client.get(f"/s/{expired}").status_code == 410
    assert client.get("/s/unknown").status_code == 404
    assert client.get(f"/s/{revoked}/download").status_code == 410
    assert client.get(f"/s/{expired}/download").status_code == 410


def test_disabling_owner_does_not_change_public_share_behaviour(client, app):
    admin_id = make_user(app, username="root", role="admin")
    user_id = make_user(app, username="owner")
    file_id, _, _ = insert_file(app, user_id, "public.txt", b"still-available")
    _, token = insert_share(app, user_id, file_id)

    admin_client = app.test_client()
    sign_in(admin_client, admin_id)
    response = api_patch(
        admin_client, f"/api/admin/users/{user_id}", {"is_active": False}
    )
    assert response.status_code == 200

    assert client.get(f"/api/s/{token}").status_code == 200
    download = client.get(f"/s/{token}/download")
    assert download.status_code == 200
    assert download.data == b"still-available"


def test_revoke_is_owner_scoped_idempotent_and_audited(client, app):
    owner_id = make_user(app, username="owner")
    other_id = make_user(app, username="other")
    file_id, _, _ = insert_file(app, owner_id)
    share_id, token = insert_share(app, owner_id, file_id)

    sign_in(client, other_id)
    response = api_post(client, f"/api/shares/{share_id}/revoke", payload=None)
    assert response.status_code == 404

    sign_in(client, owner_id)
    response = api_post(client, f"/api/shares/{share_id}/revoke", payload=None)
    assert response.status_code == 200
    assert one(app, "SELECT revoked FROM shares WHERE id = ?",
               (share_id,))["revoked"] == 1
    assert client.get(f"/api/s/{token}").status_code == 410
    assert client.get(f"/s/{token}/download").status_code == 410
    assert len(audit_entries(app, "share_revoked")) == 1

    response = api_post(client, f"/api/shares/{share_id}/revoke", payload=None)
    assert response.status_code == 200
    assert len(audit_entries(app, "share_revoked")) == 1

    response = api_post(client, "/api/shares/99999/revoke", payload=None)
    assert response.status_code == 404


def test_revoke_requires_csrf_and_auth(client, app):
    user_id = make_user(app)
    file_id, _, _ = insert_file(app, user_id)
    share_id, _ = insert_share(app, user_id, file_id)

    response = client.post(f"/api/shares/{share_id}/revoke")
    assert response.status_code == 401

    sign_in(client, user_id)
    response = client.post(f"/api/shares/{share_id}/revoke")
    assert response.status_code == 400
    assert one(app, "SELECT revoked FROM shares WHERE id = ?",
               (share_id,))["revoked"] == 0


def test_active_file_listing_for_sharing_is_owner_scoped(client, app):
    owner_id = make_user(app, username="owner")
    other_id = make_user(app, username="other")
    insert_file(app, owner_id, "active.txt", b"a")
    insert_file(app, owner_id, "deleted.txt", b"b", status="deleted",
                deleted_at=iso(days=-1))
    insert_file(app, other_id, "foreign.txt", b"c")

    sign_in(client, owner_id)
    body = client.get("/api/files/active").get_json()
    names = [row["original_filename"] for row in body["files"]]
    assert names == ["active.txt"]


def test_public_page_escapes_hostile_filenames(client, app):
    user_id = make_user(app)
    hostile = "<script>alert(1)</script>.txt"
    file_id, _, _ = insert_file(app, user_id, hostile, b"x")
    _, token = insert_share(app, user_id, file_id)

    page = client.get(f"/s/{token}")
    assert page.status_code == 200
    assert b"<script>alert(1)</script>" not in page.data
    assert b"&lt;script&gt;" in page.data

    download = client.get(f"/s/{token}/download")
    assert download.status_code == 200
    disposition = download.headers["Content-Disposition"]
    assert disposition.startswith("attachment;")
    assert "\r" not in disposition and "\n" not in disposition


def test_symlinked_public_file_is_rejected_when_supported(client, app, tmp_path):
    user_id = make_user(app)
    file_id, stored, _ = insert_file(app, user_id, "link.txt", b"real")
    _, token = insert_share(app, user_id, file_id)
    target = tmp_path / "outside.txt"
    target.write_bytes(b"outside")

    link = physical_path(app, user_id, stored)
    link.unlink()
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic links are not supported in this environment")

    assert client.get(f"/api/s/{token}").status_code == 404
    assert client.get(f"/s/{token}/download").status_code == 404
