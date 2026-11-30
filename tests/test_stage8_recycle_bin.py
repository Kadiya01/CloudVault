"""Stage 8: recycle bin restore, expiry and permanent deletion."""

from app import database

from stage8_helpers import (
    all_rows,
    api_post,
    audit_entries,
    backup_dir,
    count,
    form_post,
    insert_file,
    iso,
    make_user,
    one,
    physical_path,
    sign_in,
    upload,
)


def soft_delete(client, file_id):
    return form_post(client, f"/files/{file_id}/delete")


def test_soft_delete_hides_file_but_keeps_usage_and_data(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    response, row = upload(client, app, user_id, "notes.txt", b"payload")
    client.get(response.headers["Location"])

    response = soft_delete(client, row["id"])
    assert response.status_code == 302
    client.get(response.headers["Location"])

    stored = one(app, "SELECT * FROM files WHERE id = ?", (row["id"],))
    assert stored["status"] == "deleted"
    assert stored["deleted_at"] is not None
    assert physical_path(app, user_id, stored["stored_filename"]).is_file()
    assert one(app, "SELECT used_bytes FROM users WHERE id = ?",
               (user_id,))["used_bytes"] == 7

    listing = client.get("/files").get_data(as_text=True)
    assert "notes.txt" not in listing

    body = client.get("/api/recycle-bin").get_json()
    assert body["retention_days"] == 30
    assert len(body["files"]) == 1
    assert body["files"][0]["is_expired"] is False
    assert body["files"][0]["expires_at"]


def test_recycle_bin_is_owner_scoped_and_marks_expiry(client, app):
    owner_id = make_user(app, username="owner")
    other_id = make_user(app, username="other")
    insert_file(app, owner_id, "recent.txt", b"a", status="deleted",
                deleted_at=iso(days=-1))
    insert_file(app, owner_id, "expired.txt", b"b", status="deleted",
                deleted_at=iso(days=-31))
    insert_file(app, other_id, "foreign.txt", b"c", status="deleted",
                deleted_at=iso(days=-1))

    sign_in(client, owner_id)
    body = client.get("/api/recycle-bin").get_json()
    names = {row["original_filename"] for row in body["files"]}
    assert names == {"recent.txt", "expired.txt"}
    expired = [row for row in body["files"]
               if row["original_filename"] == "expired.txt"][0]
    assert expired["is_expired"] is True

    assert client.get("/api/recycle-bin").status_code == 200


def test_restore_round_trip_is_atomic_and_audited(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    _, row = upload(client, app, user_id, "notes.txt", b"payload")
    soft_delete(client, row["id"])

    response = api_post(client, f"/api/recycle-bin/files/{row['id']}/restore")
    assert response.status_code == 200
    restored = one(app, "SELECT * FROM files WHERE id = ?", (row["id"],))
    assert restored["status"] == "active"
    assert restored["deleted_at"] is None
    assert "notes.txt" in client.get("/files").get_data(as_text=True)

    entries = audit_entries(app, "file_restored_from_recycle_bin")
    assert len(entries) == 1
    assert entries[0]["entity_id"] == row["id"]
    assert entries[0]["details"] == "{}"

    response = api_post(client, f"/api/recycle-bin/files/{row['id']}/restore")
    assert response.status_code == 404


def test_expired_file_cannot_be_restored(client, app):
    user_id = make_user(app)
    file_id, _, _ = insert_file(
        app, user_id, "old.txt", b"x", status="deleted",
        deleted_at=iso(days=-31),
    )
    sign_in(client, user_id)
    response = api_post(client, f"/api/recycle-bin/files/{file_id}/restore")
    assert response.status_code == 410
    assert one(app, "SELECT status FROM files WHERE id = ?",
               (file_id,))["status"] == "deleted"


def test_restore_blocks_missing_or_unsafe_physical_files(client, app):
    user_id = make_user(app)
    file_id, stored, path = insert_file(
        app, user_id, "gone.txt", b"x", status="deleted",
        deleted_at=iso(days=-1),
    )
    sign_in(client, user_id)
    path.unlink()
    response = api_post(client, f"/api/recycle-bin/files/{file_id}/restore")
    assert response.status_code == 409
    assert response.is_json

    file_id2, _, _ = insert_file(
        app, user_id, "unsafe.txt", b"y", status="deleted",
        deleted_at=iso(days=-1),
    )
    connection = database.connect(app.config["DATABASE"])
    try:
        connection.execute(
            "UPDATE files SET stored_filename = ? WHERE id = ?",
            ("../../escape.txt", file_id2),
        )
        connection.commit()
    finally:
        connection.close()
    response = api_post(client, f"/api/recycle-bin/files/{file_id2}/restore")
    assert response.status_code == 409
    assert response.is_json
    assert b"escape.txt" not in response.data


def test_permanent_delete_removes_rows_objects_and_usage(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    _, row = upload(client, app, user_id, "notes.txt", b"payload")
    backup_root = backup_dir(app, user_id, row["id"])
    assert any(backup_root.iterdir())
    soft_delete(client, row["id"])
    stored_path = physical_path(app, user_id, row["stored_filename"])

    response = api_post(
        client, f"/api/recycle-bin/files/{row['id']}/delete",
        payload=None,
    )
    assert response.status_code == 200
    body = response.get_json()
    assert body["success"] is True

    assert one(app, "SELECT * FROM files WHERE id = ?", (row["id"],)) is None
    assert count(app, "SELECT COUNT(*) FROM file_versions WHERE file_id = ?",
                 (row["id"],)) == 0
    assert count(
        app, "SELECT COUNT(*) FROM backup_checks WHERE file_version_id IN "
        "(SELECT id FROM file_versions WHERE file_id = ?)", (row["id"],)
    ) == 0
    assert not stored_path.exists()
    assert not any(backup_root.glob("*")) if backup_root.exists() else True
    assert one(app, "SELECT used_bytes FROM users WHERE id = ?",
               (user_id,))["used_bytes"] == 0
    entries = audit_entries(app, "file_permanently_deleted")
    assert len(entries) == 1
    assert entries[0]["entity_id"] == row["id"]
    assert '"recycle_bin"' in entries[0]["details"]

    again = api_post(
        client, f"/api/recycle-bin/files/{row['id']}/delete", payload=None
    )
    assert again.status_code == 404


def test_permanent_delete_requires_deleted_file_and_owner(client, app):
    owner_id = make_user(app, username="owner")
    other_id = make_user(app, username="other")
    active_id, _, _ = insert_file(app, owner_id, "active.txt", b"x")
    deleted_id, _, _ = insert_file(
        app, owner_id, "deleted.txt", b"y", status="deleted",
        deleted_at=iso(days=-1),
    )

    sign_in(client, owner_id)
    response = api_post(
        client, f"/api/recycle-bin/files/{active_id}/delete", payload=None
    )
    assert response.status_code == 404

    sign_in(client, other_id)
    response = api_post(
        client, f"/api/recycle-bin/files/{deleted_id}/delete", payload=None
    )
    assert response.status_code == 404
    assert one(app, "SELECT id FROM files WHERE id = ?",
               (deleted_id,)) is not None


def test_purge_deletes_only_expired_files_and_is_idempotent(client, app):
    user_id = make_user(app)
    expired_id, _, expired_path = insert_file(
        app, user_id, "expired.txt", b"old", status="deleted",
        deleted_at=iso(days=-31),
    )
    recent_id, _, recent_path = insert_file(
        app, user_id, "recent.txt", b"new", status="deleted",
        deleted_at=iso(days=-1),
    )
    boundary_id, _, _ = insert_file(
        app, user_id, "boundary.txt", b"edge", status="deleted",
        deleted_at=iso(days=-29, seconds=-82800),
    )

    sign_in(client, user_id)
    response = api_post(client, "/api/recycle-bin/purge", payload=None)
    assert response.status_code == 200
    body = response.get_json()
    assert body["deleted_count"] == 1
    assert body["failed_count"] == 0
    assert one(app, "SELECT id FROM files WHERE id = ?",
               (expired_id,)) is None
    assert not expired_path.exists()
    assert one(app, "SELECT id FROM files WHERE id = ?", (recent_id,))
    assert one(app, "SELECT id FROM files WHERE id = ?", (boundary_id,))
    assert recent_path.exists()

    again = api_post(client, "/api/recycle-bin/purge", payload=None)
    assert again.get_json()["deleted_count"] == 0


def test_purge_reports_unsafe_paths_without_deleting_rows(client, app):
    user_id = make_user(app)
    file_id, _, _ = insert_file(
        app, user_id, "unsafe.txt", b"x", status="deleted",
        deleted_at=iso(days=-31),
    )
    connection = database.connect(app.config["DATABASE"])
    try:
        connection.execute(
            "UPDATE files SET stored_filename = ? WHERE id = ?",
            ("../../escape.txt", file_id),
        )
        connection.commit()
    finally:
        connection.close()

    sign_in(client, user_id)
    response = api_post(client, "/api/recycle-bin/purge", payload=None)
    assert response.status_code == 207
    body = response.get_json()
    assert body["deleted_count"] == 0
    assert body["failed_count"] == 1
    assert one(app, "SELECT id FROM files WHERE id = ?", (file_id,))


def test_permanent_delete_rolls_back_objects_on_audit_failure(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    _, row = upload(client, app, user_id, "notes.txt", b"payload")
    soft_delete(client, row["id"])
    stored_path = physical_path(app, user_id, row["stored_filename"])

    connection = database.connect(app.config["DATABASE"])
    try:
        connection.execute(
            "CREATE TRIGGER fail_recycle_audit "
            "BEFORE INSERT ON activity_logs "
            "WHEN NEW.action = 'file_permanently_deleted' "
            "BEGIN INSERT INTO __forced_failure (id) VALUES (1); END"
        )
        connection.commit()
    finally:
        connection.close()

    app.config["PROPAGATE_EXCEPTIONS"] = False
    try:
        response = api_post(
            client, f"/api/recycle-bin/files/{row['id']}/delete",
            payload=None,
        )
    finally:
        connection = database.connect(app.config["DATABASE"])
        try:
            connection.execute("DROP TRIGGER IF EXISTS fail_recycle_audit")
            connection.commit()
        finally:
            connection.close()

    assert response.status_code == 500
    stored = one(app, "SELECT status FROM files WHERE id = ?", (row["id"],))
    assert stored["status"] == "deleted"
    assert stored_path.is_file()
    assert audit_entries(app, "file_permanently_deleted") == []


def test_restore_rolls_back_status_on_audit_failure(client, app):
    user_id = make_user(app)
    file_id, _, path = insert_file(
        app, user_id, "deleted.txt", b"x", status="deleted",
        deleted_at=iso(days=-1),
    )
    sign_in(client, user_id)

    connection = database.connect(app.config["DATABASE"])
    try:
        connection.execute(
            "CREATE TRIGGER fail_restore_audit "
            "BEFORE INSERT ON activity_logs "
            "WHEN NEW.action = 'file_restored_from_recycle_bin' "
            "BEGIN INSERT INTO __forced_failure (id) VALUES (1); END"
        )
        connection.commit()
    finally:
        connection.close()

    app.config["PROPAGATE_EXCEPTIONS"] = False
    try:
        response = api_post(
            client, f"/api/recycle-bin/files/{file_id}/restore", payload=None
        )
    finally:
        connection = database.connect(app.config["DATABASE"])
        try:
            connection.execute(
                "DROP TRIGGER IF EXISTS fail_restore_audit"
            )
            connection.commit()
        finally:
            connection.close()

    assert response.status_code == 500
    assert one(app, "SELECT status FROM files WHERE id = ?",
               (file_id,))["status"] == "deleted"
    assert audit_entries(app, "file_restored_from_recycle_bin") == []
    assert all_rows(
        app, "SELECT * FROM files WHERE id = ?", (file_id,)
    )[0]["deleted_at"] is not None
    assert path.is_file()
