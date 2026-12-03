"""Stage 8: resumable upload regression, integrity and cleanup."""

import hashlib
from pathlib import Path

from app import database, uploads

from stage8_helpers import (
    CSRF_TOKEN,
    api_post,
    audit_entries,
    count,
    execute,
    insert_file,
    insert_folder,
    make_user,
    one,
    physical_path,
    sign_in,
)

CHUNK = uploads.CHUNK_SIZE


def start(client, filename="big.txt", size=CHUNK + 5, folder_id=None):
    payload = {"filename": filename, "size": size}
    if folder_id is not None:
        payload["folder_id"] = folder_id
    return api_post(client, "/api/uploads/start", payload)


def put_chunk(client, upload_id, index, data):
    return client.put(
        f"/api/uploads/{upload_id}/chunk/{index}",
        data=data,
        headers={"X-CSRF-Token": CSRF_TOKEN},
        content_type="application/octet-stream",
    )


def complete(client, upload_id):
    return api_post(client, f"/api/uploads/{upload_id}/complete", payload=None)


def test_start_validation(client, app):
    user_id = make_user(app)
    foreign_id = make_user(app, username="other")
    foreign_folder = insert_folder(app, foreign_id, "Foreign")

    assert start(client).status_code == 401

    sign_in(client, user_id)
    assert client.post(
        "/api/uploads/start", json={"filename": "x.txt", "size": 1}
    ).status_code == 400
    assert api_post(client, "/api/uploads/start", []).status_code == 400
    assert start(client, filename="evil.exe").status_code == 400
    assert start(client, filename="noext").status_code == 400
    assert start(client, size=0).status_code == 400
    assert start(client, size="10").status_code == 400
    assert start(client, size=True).status_code == 400
    assert start(client, folder_id=foreign_folder).status_code == 404
    assert start(client, size=app.config["MAX_CONTENT_LENGTH"] + 1).status_code == 413


def test_start_rejects_upload_over_quota(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    app.config["DEFAULT_USER_QUOTA_BYTES"] = 100
    assert start(client, size=101).status_code == 409


def test_complete_chunked_upload_creates_verified_file(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    content = (b"a" * CHUNK) + b"tail!"
    response = start(client, size=len(content))
    assert response.status_code == 201
    upload_id = response.get_json()["upload_id"]
    assert response.get_json()["total_chunks"] == 2

    first = put_chunk(client, upload_id, 0, content[:CHUNK])
    assert first.status_code == 200
    assert first.get_json()["received_chunk_count"] == 1
    assert first.get_json()["received_bytes"] == CHUNK

    status = client.get(f"/api/uploads/{upload_id}/status")
    assert status.status_code == 200
    assert status.get_json()["missing_chunks"] == [1]
    assert status.get_json()["status"] == "in_progress"

    second = put_chunk(client, upload_id, 1, content[CHUNK:])
    assert second.status_code == 200
    assert second.get_json()["received_chunk_count"] == 2

    response = complete(client, upload_id)
    assert response.status_code == 201
    body = response.get_json()
    assert body["size_bytes"] == len(content)
    assert body["checksum_sha256"] == hashlib.sha256(content).hexdigest()
    assert body["status"] == "completed"

    row = one(app, "SELECT * FROM files WHERE id = ?", (body["file_id"],))
    assert row["original_filename"] == "big.txt"
    assert row["stored_filename"] not in ("", None)
    assert physical_path(
        app, user_id, row["stored_filename"]
    ).read_bytes() == content
    assert count(
        app, "SELECT COUNT(*) FROM file_versions WHERE file_id = ?",
        (row["id"],),
    ) == 1
    assert one(app, "SELECT used_bytes FROM users WHERE id = ?",
               (user_id,))["used_bytes"] == len(content)

    session = one(
        app, "SELECT * FROM upload_sessions WHERE upload_id = ?", (upload_id,)
    )
    assert session["status"] == "completed"
    assert session["file_id"] == row["id"]
    assert not (
        Path(app.config["TEMPORARY_UPLOADS_DIR"]) / upload_id
    ).exists()

    assert complete(client, upload_id).status_code == 409


def test_chunk_validation_and_duplicate_chunk(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    upload_id = start(client, size=CHUNK + 5).get_json()["upload_id"]

    assert put_chunk(client, upload_id, 0, b"short").status_code == 400
    assert put_chunk(client, upload_id, 5, b"x").status_code == 400
    assert put_chunk(client, "f" * 32, 0, b"x" * CHUNK).status_code == 404
    assert put_chunk(client, "not-hex", 0, b"x").status_code == 404

    assert put_chunk(client, upload_id, 0, b"a" * CHUNK).status_code == 200
    again = put_chunk(client, upload_id, 0, b"b" * CHUNK)
    assert again.status_code == 200
    assert again.get_json()["received_chunk_count"] == 1
    assert again.get_json()["received_bytes"] == CHUNK

    partial = complete(client, upload_id)
    assert partial.status_code == 409
    assert "Missing chunks" in partial.get_json()["error"]

    assert put_chunk(client, upload_id, 1, b"tail!").status_code == 200
    assert complete(client, upload_id).status_code == 201


def test_chunk_and_complete_enforce_ownership(client, app):
    owner_id = make_user(app, username="owner")
    other_id = make_user(app, username="other")
    sign_in(client, owner_id)
    upload_id = start(client, size=CHUNK + 5).get_json()["upload_id"]

    sign_in(client, other_id)
    assert client.get(f"/api/uploads/{upload_id}/status").status_code == 404
    assert put_chunk(client, upload_id, 0, b"a" * CHUNK).status_code == 404
    assert complete(client, upload_id).status_code == 404


def test_quota_is_rechecked_at_completion(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    upload_id = start(client, size=CHUNK + 5).get_json()["upload_id"]
    assert put_chunk(client, upload_id, 0, b"a" * CHUNK).status_code == 200
    assert put_chunk(client, upload_id, 1, b"tail!").status_code == 200

    insert_file(app, user_id, "filler.txt", b"z" * 1024)
    execute(app, "UPDATE users SET quota_bytes = 10 WHERE id = ?", (user_id,))

    response = complete(client, upload_id)
    assert response.status_code == 409
    assert count(app, "SELECT COUNT(*) FROM files WHERE user_id = ?",
                 (user_id,)) == 1
    session = one(
        app, "SELECT status FROM upload_sessions WHERE upload_id = ?",
        (upload_id,),
    )
    assert session["status"] == "in_progress"


def test_expired_session_cannot_be_resumed_or_completed(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    upload_id = start(client, size=CHUNK + 5).get_json()["upload_id"]
    execute(
        app,
        "UPDATE upload_sessions SET created_at = ? WHERE upload_id = ?",
        ("2020-01-01T00:00:00.000Z", upload_id),
    )

    status = client.get(f"/api/uploads/{upload_id}/status").get_json()
    assert status["status"] == "expired"
    assert status["expired"] is True
    assert put_chunk(client, upload_id, 0, b"a" * CHUNK).status_code == 410
    assert complete(client, upload_id).status_code == 410


def test_cleanup_removes_expired_sessions_and_preserves_files(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    expired_id = start(client, size=CHUNK + 5).get_json()["upload_id"]
    execute(
        app,
        "UPDATE upload_sessions SET created_at = ? WHERE upload_id = ?",
        ("2020-01-01T00:00:00.000Z", expired_id),
    )
    session_dir = Path(app.config["TEMPORARY_UPLOADS_DIR"]) / expired_id
    assert session_dir.is_dir()

    active_id = start(client, size=CHUNK + 5).get_json()["upload_id"]
    assert put_chunk(client, active_id, 0, b"a" * CHUNK).status_code == 200
    assert put_chunk(client, active_id, 1, b"tail!").status_code == 200
    completed = complete(client, active_id).get_json()
    stored = physical_path(
        app,
        user_id,
        one(app, "SELECT stored_filename FROM files WHERE id = ?",
            (completed["file_id"],))["stored_filename"],
    )

    connection = database.connect(app.config["DATABASE"])
    try:
        stats = uploads.cleanup_expired_uploads(
            connection, app.config["TEMPORARY_UPLOADS_DIR"]
        )
    finally:
        connection.close()

    assert stats["directories_removed"] >= 1
    assert stats["sessions_aborted"] == 1
    assert stats["errors"] == 0
    assert not session_dir.exists()
    assert stored.is_file()
    assert one(
        app, "SELECT status FROM upload_sessions WHERE upload_id = ?",
        (expired_id,),
    )["status"] == "aborted"

    connection = database.connect(app.config["DATABASE"])
    try:
        stats = uploads.cleanup_expired_uploads(
            connection, app.config["TEMPORARY_UPLOADS_DIR"]
        )
    finally:
        connection.close()
    assert stats["sessions_aborted"] == 0


def test_completion_rolls_back_when_backup_creation_fails(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    upload_id = start(client, size=CHUNK + 5).get_json()["upload_id"]
    assert put_chunk(client, upload_id, 0, b"a" * CHUNK).status_code == 200
    assert put_chunk(client, upload_id, 1, b"tail!").status_code == 200

    connection = database.connect(app.config["DATABASE"])
    try:
        connection.execute(
            "CREATE TRIGGER fail_version_insert "
            "BEFORE INSERT ON file_versions "
            "BEGIN INSERT INTO __forced_failure (id) VALUES (1); END"
        )
        connection.commit()
    finally:
        connection.close()

    try:
        response = complete(client, upload_id)
    finally:
        connection = database.connect(app.config["DATABASE"])
        try:
            connection.execute(
                "DROP TRIGGER IF EXISTS fail_version_insert"
            )
            connection.commit()
        finally:
            connection.close()

    assert response.status_code == 500
    assert response.is_json
    assert count(app, "SELECT COUNT(*) FROM files") == 0
    assert count(app, "SELECT COUNT(*) FROM file_versions") == 0
    assert one(
        app, "SELECT status FROM upload_sessions WHERE upload_id = ?",
        (upload_id,),
    )["status"] == "in_progress"
    storage = Path(app.config["STORAGE_DIR"]) / str(user_id)
    assert list(storage.glob("*")) == []
    assert audit_entries(app) == []
