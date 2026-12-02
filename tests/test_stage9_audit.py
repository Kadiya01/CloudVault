"""Stage 9 FR10: upload, download, soft-delete and public-share audit events."""

import json
from pathlib import Path

from app import uploads

from stage8_helpers import (
    CSRF_TOKEN,
    api_post,
    audit_entries,
    count,
    execute,
    form_post,
    insert_file,
    insert_share,
    make_user,
    one,
    physical_path,
    sign_in,
    upload,
)


def _fail_on_action(app, action, trigger_name):
    execute(
        app,
        f"CREATE TRIGGER {trigger_name} BEFORE INSERT ON activity_logs "
        f"WHEN NEW.action = '{action}' "
        "BEGIN INSERT INTO __forced_missing_audit_table (id) VALUES (1); END",
    )


def _drop_trigger(app, name):
    execute(app, f"DROP TRIGGER IF EXISTS {name}")


def test_direct_upload_writes_atomic_audit_event(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    _, row = upload(client, app, user_id, "audited.txt", b"audit-me")

    entries = audit_entries(app, "file_uploaded")
    assert len(entries) == 1
    entry = entries[0]
    assert entry["user_id"] == user_id
    assert entry["entity_type"] == "file"
    assert entry["entity_id"] == row["id"]
    details = json.loads(entry["details"])
    assert details == {
        "filename": "audited.txt",
        "folder_id": None,
        "size_bytes": 8,
        "source": "direct",
    }
    assert "ip_address" in entry.keys()


def test_resumable_upload_completion_writes_audit_event(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    content = b"chunked-audit"
    started = api_post(
        client, "/api/uploads/start", {"filename": "chunked.txt", "size": len(content)}
    )
    assert started.status_code == 201
    upload_id = started.get_json()["upload_id"]
    chunk = client.put(
        f"/api/uploads/{upload_id}/chunk/0",
        data=content,
        headers={"X-CSRF-Token": CSRF_TOKEN},
        content_type="application/octet-stream",
    )
    assert chunk.status_code == 200
    completed = api_post(client, f"/api/uploads/{upload_id}/complete", payload=None)
    assert completed.status_code == 201

    entries = audit_entries(app, "file_uploaded")
    assert len(entries) == 1
    details = json.loads(entries[0]["details"])
    assert details["source"] == "resumable"
    assert details["filename"] == "chunked.txt"
    assert details["size_bytes"] == len(content)


def test_download_and_soft_delete_write_audit_events(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    _, row = upload(client, app, user_id, "lifecycle.txt", b"payload")

    download = client.get(f"/files/{row['id']}/download")
    assert download.status_code == 200

    form_post(client, f"/files/{row['id']}/delete")

    downloads = audit_entries(app, "file_downloaded")
    assert len(downloads) == 1
    assert downloads[0]["entity_id"] == row["id"]
    assert json.loads(downloads[0]["details"])["filename"] == "lifecycle.txt"

    deletions = audit_entries(app, "file_soft_deleted")
    assert len(deletions) == 1
    assert deletions[0]["entity_id"] == row["id"]
    assert one(app, "SELECT status FROM files WHERE id = ?", (row["id"],))["status"] == "deleted"


def test_public_share_page_and_download_are_audited_without_token(client, app):
    user_id = make_user(app)
    file_id, _, _ = insert_file(app, user_id, "public.txt", b"public")
    share_id, token = insert_share(app, user_id, file_id)

    assert client.get(f"/s/{token}").status_code == 200
    assert client.get(f"/s/{token}/download").status_code == 200

    opened = audit_entries(app, "public_share_opened")
    downloaded = audit_entries(app, "public_share_downloaded")
    assert len(opened) == 1 and len(downloaded) == 1
    for entry in (opened[0], downloaded[0]):
        assert entry["user_id"] is None
        assert entry["entity_type"] == "share"
        assert entry["entity_id"] == share_id
        assert token not in (entry["details"] or "")
    assert json.loads(downloaded[0]["details"])["file_id"] == file_id


def test_upload_audit_failure_rolls_back_file_and_physical_objects(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    _fail_on_action(app, "file_uploaded", "fail_upload_audit")
    try:
        response = upload(client, app, user_id, "rollback.txt", b"rollback")
    finally:
        _drop_trigger(app, "fail_upload_audit")

    assert response[0].status_code == 302
    assert count(app, "SELECT COUNT(*) FROM files WHERE user_id = ?", (user_id,)) == 0
    assert count(app, "SELECT COUNT(*) FROM file_versions") == 0
    assert not [
        path for path in Path(app.config["STORAGE_DIR"]).rglob("*") if path.is_file()
    ]
    assert not [
        path for path in Path(app.config["BACKUP_DIR"]).rglob("*") if path.is_file()
    ]
    assert audit_entries(app, "file_uploaded") == []


def test_soft_delete_audit_failure_rolls_back_status(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    _, row = upload(client, app, user_id, "keep.txt", b"keep")
    _fail_on_action(app, "file_soft_deleted", "fail_delete_audit")
    try:
        form_post(client, f"/files/{row['id']}/delete")
    finally:
        _drop_trigger(app, "fail_delete_audit")

    assert one(app, "SELECT status FROM files WHERE id = ?", (row["id"],))["status"] == "active"
    assert audit_entries(app, "file_soft_deleted") == []


def test_download_logging_failure_never_blocks_bytes(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    _, row = upload(client, app, user_id, "serve.txt", b"serve-anyway")
    _fail_on_action(app, "file_downloaded", "fail_download_audit")
    try:
        response = client.get(f"/files/{row['id']}/download")
    finally:
        _drop_trigger(app, "fail_download_audit")

    assert response.status_code == 200
    assert response.data == b"serve-anyway"
    assert audit_entries(app, "file_downloaded") == []


def test_public_download_logging_failure_never_blocks_bytes(client, app):
    user_id = make_user(app)
    file_id, _, _ = insert_file(app, user_id, "public.txt", b"public-anyway")
    _, token = insert_share(app, user_id, file_id)
    _fail_on_action(app, "public_share_downloaded", "fail_public_audit")
    try:
        response = client.get(f"/s/{token}/download")
    finally:
        _drop_trigger(app, "fail_public_audit")

    assert response.status_code == 200
    assert response.data == b"public-anyway"
    assert audit_entries(app, "public_share_downloaded") == []
