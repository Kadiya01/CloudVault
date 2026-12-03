"""Stage 9 FR9: safe administrator-only permanent account deletion."""

import io
import json
import threading
from pathlib import Path

from app import admin

from stage8_helpers import (
    CSRF_TOKEN,
    api_delete,
    audit_entries,
    count,
    execute,
    insert_folder,
    insert_share,
    insert_tag,
    make_user,
    new_client,
    one,
    physical_path,
    sign_in,
    upload,
)

SESSION_ID = "b" * 32


def _build_disposable_account(app, username="doomed"):
    user_id = make_user(app, username=username, quota_bytes=100000)
    client = new_client(app, user_id)
    _, file_row = upload(client, app, user_id, "private.txt", b"private-payload")
    folder_id = insert_folder(app, user_id, "Documents")
    tag_id = insert_tag(app, user_id, "secret")
    execute(
        app,
        "INSERT INTO file_tags (file_id, tag_id, user_id) VALUES (?, ?, ?)",
        (file_row["id"], tag_id, user_id),
    )
    share_id, token = insert_share(app, user_id, file_row["id"])

    session_dir = Path(app.config["TEMPORARY_UPLOADS_DIR"]) / SESSION_ID
    session_dir.mkdir(parents=True, exist_ok=True)
    (session_dir / "0.chunk").write_bytes(b"pending")
    execute(
        app,
        "INSERT INTO upload_sessions "
        "(user_id, upload_id, original_filename, total_size, total_chunks, "
        "received_bytes, received_chunks) VALUES (?, ?, 'pending.txt', 7, 1, 0, 0)",
        (user_id, SESSION_ID),
    )
    execute(
        app,
        "INSERT INTO activity_logs (user_id, action, entity_type, entity_id) "
        "VALUES (?, 'pre_delete_marker', 'user', ?)",
        (user_id, user_id),
    )
    return {
        "user_id": user_id,
        "file_id": file_row["id"],
        "stored": file_row["stored_filename"],
        "folder_id": folder_id,
        "tag_id": tag_id,
        "share_id": share_id,
        "token": token,
        "session_dir": session_dir,
    }


def test_successful_deletion_removes_records_objects_and_share_access(client, app):
    admin_id = make_user(app, username="root", role="admin")
    target = _build_disposable_account(app)
    sign_in(client, admin_id)

    response = api_delete(client, f"/api/admin/users/{target['user_id']}")
    assert response.status_code == 200
    body = response.get_json()
    assert body["success"] is True
    assert body["cleanup_complete"] is True
    assert body["cleanup_failures"] == 0
    assert body["deleted_user"]["username"] == "doomed"
    assert body["summary"]["files"] == 1
    assert body["summary"]["file_versions"] == 1

    assert count(app, "SELECT COUNT(*) FROM users WHERE id = ?", (target["user_id"],)) == 0
    assert count(app, "SELECT COUNT(*) FROM files WHERE user_id = ?", (target["user_id"],)) == 0
    assert count(app, "SELECT COUNT(*) FROM folders WHERE user_id = ?", (target["user_id"],)) == 0
    assert count(app, "SELECT COUNT(*) FROM tags WHERE user_id = ?", (target["user_id"],)) == 0
    assert count(app, "SELECT COUNT(*) FROM file_tags WHERE user_id = ?", (target["user_id"],)) == 0
    assert count(app, "SELECT COUNT(*) FROM shares WHERE user_id = ?", (target["user_id"],)) == 0
    assert count(
        app, "SELECT COUNT(*) FROM upload_sessions WHERE user_id = ?", (target["user_id"],)
    ) == 0
    assert count(
        app,
        "SELECT COUNT(*) FROM file_versions v JOIN files f ON f.id = v.file_id "
        "WHERE f.user_id = ?",
        (target["user_id"],),
    ) == 0

    assert not (Path(app.config["STORAGE_DIR"]) / str(target["user_id"])).exists()
    assert not (Path(app.config["BACKUP_DIR"]) / str(target["user_id"])).exists()
    assert not target["session_dir"].exists()
    assert client.get(f"/api/s/{target['token']}").status_code == 404
    assert client.get(f"/s/{target['token']}/download").status_code == 404

    marker = audit_entries(app, "pre_delete_marker")
    assert len(marker) == 1
    assert marker[0]["user_id"] is None

    deleted = audit_entries(app, "admin_user_deleted")
    assert len(deleted) == 1
    assert deleted[0]["user_id"] == admin_id
    details = json.loads(deleted[0]["details"])
    assert details["target_id"] == target["user_id"]
    assert details["target_username"] == "doomed"


def test_self_deletion_is_rejected(client, app):
    admin_id = make_user(app, username="root", role="admin")
    sign_in(client, admin_id)

    response = api_delete(client, f"/api/admin/users/{admin_id}")
    assert response.status_code == 409
    assert response.is_json
    assert "own account" in response.get_json()["error"]
    assert count(app, "SELECT COUNT(*) FROM users WHERE id = ?", (admin_id,)) == 1


def test_missing_unauthorized_and_csrf_failures(client, app):
    admin_id = make_user(app, username="root", role="admin")
    target_id = make_user(app, username="target")

    assert api_delete(client, f"/api/admin/users/{target_id}").status_code == 401

    sign_in(client, make_user(app, username="normal"))
    assert api_delete(client, f"/api/admin/users/{target_id}").status_code == 403

    sign_in(client, admin_id)
    assert api_delete(client, f"/api/admin/users/{target_id}", csrf=None).status_code == 400
    assert api_delete(client, "/api/admin/users/99999").status_code == 404
    assert count(app, "SELECT COUNT(*) FROM users WHERE id = ?", (target_id,)) == 1


def test_deleting_another_administrator_keeps_one_active_admin(client, app):
    admin_one = make_user(app, username="admin-one", role="admin")
    admin_two = make_user(app, username="admin-two", role="admin")
    sign_in(client, admin_one)

    response = api_delete(client, f"/api/admin/users/{admin_two}")
    assert response.status_code == 200
    assert count(
        app,
        "SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1",
    ) == 1


def test_concurrent_deletions_of_same_target_only_succeed_once(app):
    admin_one = make_user(app, username="admin-one", role="admin")
    admin_two = make_user(app, username="admin-two", role="admin")
    target_id = make_user(app, username="target")
    clients = [new_client(app, admin_one), new_client(app, admin_two)]
    barrier = threading.Barrier(2)
    results = []

    def run(index):
        barrier.wait(timeout=10)
        response = api_delete(clients[index], f"/api/admin/users/{target_id}")
        results.append((response.status_code, response.get_json()))

    threads = [threading.Thread(target=run, args=(index,)) for index in (0, 1)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    statuses = sorted(status for status, _ in results)
    assert statuses == [200, 404]
    assert count(app, "SELECT COUNT(*) FROM users WHERE id = ?", (target_id,)) == 0
    assert len(audit_entries(app, "admin_user_deleted")) == 1


def test_concurrent_mutual_admin_deletion_leaves_one_admin(app):
    admin_a = make_user(app, username="admin-a", role="admin")
    admin_b = make_user(app, username="admin-b", role="admin")
    client_a = new_client(app, admin_a)
    client_b = new_client(app, admin_b)
    barrier = threading.Barrier(2)
    results = []

    def run(client, target):
        barrier.wait(timeout=10)
        response = api_delete(client, f"/api/admin/users/{target}")
        results.append(response.status_code)

    threads = [
        threading.Thread(target=run, args=(client_a, admin_b)),
        threading.Thread(target=run, args=(client_b, admin_a)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert 200 in results
    assert count(
        app,
        "SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1",
    ) >= 1
    assert len(audit_entries(app, "admin_user_deleted")) == 1


def test_database_failure_rolls_back_database_and_quarantined_objects(client, app):
    admin_id = make_user(app, username="root", role="admin")
    target = _build_disposable_account(app)
    execute(
        app,
        "CREATE TRIGGER fail_delete_audit BEFORE INSERT ON activity_logs "
        "WHEN NEW.action = 'admin_user_deleted' "
        "BEGIN INSERT INTO __forced_missing_audit_table (id) VALUES (1); END",
    )
    sign_in(client, admin_id)
    try:
        response = api_delete(client, f"/api/admin/users/{target['user_id']}")
    finally:
        execute(
        app, "DROP TRIGGER IF EXISTS fail_delete_audit")

    assert response.status_code == 500
    assert response.is_json
    assert count(app, "SELECT COUNT(*) FROM users WHERE id = ?", (target["user_id"],)) == 1
    assert count(app, "SELECT COUNT(*) FROM files WHERE id = ?", (target["file_id"],)) == 1
    assert physical_path(
        app, target["user_id"], target["stored"]
    ).read_bytes() == b"private-payload"
    assert target["session_dir"].is_dir()
    assert audit_entries(app, "admin_user_deleted") == []


def test_cleanup_failure_is_reported_without_false_success(client, app, monkeypatch):
    admin_id = make_user(app, username="root", role="admin")
    target = _build_disposable_account(app)
    monkeypatch.setattr(admin, "_purge_quarantine", lambda moved: 1)
    sign_in(client, admin_id)

    response = api_delete(client, f"/api/admin/users/{target['user_id']}")
    assert response.status_code == 200
    body = response.get_json()
    assert body["success"] is True
    assert body["cleanup_complete"] is False
    assert body["cleanup_failures"] == 1
    assert "could not be removed" in body["message"]
    assert count(app, "SELECT COUNT(*) FROM users WHERE id = ?", (target["user_id"],)) == 0
    assert len(audit_entries(app, "admin_user_delete_cleanup_failed")) == 1
