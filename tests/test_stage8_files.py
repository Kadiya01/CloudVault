"""Stage 8: files, folders, tags, uploads, downloads, versions and quota."""

import hashlib

import pytest

from app import database

from stage8_helpers import (
    CSRF_TOKEN,
    all_rows,
    api_post,
    assert_used_bytes_consistent,
    audit_entries,
    backup_dir,
    connect,
    count,
    form_post,
    insert_file,
    insert_folder,
    insert_tag,
    make_user,
    one,
    physical_path,
    sign_in,
    upload,
)


def fetch_file(app, file_id):
    return one(app, "SELECT * FROM files WHERE id = ?", (file_id,))


def versions(app, file_id):
    return all_rows(
        app, "SELECT * FROM file_versions WHERE file_id = ? ORDER BY version_number",
        (file_id,),
    )


# ---------------------------------------------------------------------------
# Upload, download and integrity
# ---------------------------------------------------------------------------

def test_upload_success_creates_file_version_and_backup(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)

    response, row = upload(client, app, user_id, "notes.txt", b"hello world")
    assert response.status_code == 302
    assert row is not None
    assert row["original_filename"] == "notes.txt"
    assert row["size_bytes"] == 11
    assert row["checksum_sha256"] == hashlib.sha256(b"hello world").hexdigest()
    assert row["status"] == "active"

    path = physical_path(app, user_id, row["stored_filename"])
    assert path.read_bytes() == b"hello world"

    rows = versions(app, row["id"])
    assert len(rows) == 1
    assert rows[0]["version_number"] == 1
    assert rows[0]["checksum_sha256"] == row["checksum_sha256"]
    backup = backup_dir(app, user_id, row["id"]) / rows[0]["backup_path"].split(
        "/")[-1]
    assert backup.read_bytes() == b"hello world"

    assert one(app, "SELECT used_bytes FROM users WHERE id = ?",
               (user_id,))["used_bytes"] == 11
    assert_used_bytes_consistent(app, user_id)


def test_upload_rejects_unsafe_and_unsupported_files(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)

    cases = [
        ("malware.exe", b"x", "extension"),
        ("noextension", b"x", "extension"),
        (".bashrc", b"x", "extension"),
        ("../../etc/passwd", b"x", "extension"),
        ("", b"x", "empty filename"),
    ]
    for filename, content, label in cases:
        response, row = upload(client, app, user_id, filename, content)
        assert response.status_code == 302, label
        assert row is None, label

    response, row = upload(client, app, user_id, "empty.txt", b"")
    assert response.status_code == 302
    assert row is None
    assert count(app, "SELECT COUNT(*) FROM files") == 0


def test_upload_filename_is_normalised_but_extension_case_preserved(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    _, row = upload(client, app, user_id, "My Report.TXT", b"data")
    assert row["original_filename"] == "My_Report.TXT"


def test_upload_enforces_per_user_quota(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    app.config["DEFAULT_USER_QUOTA_BYTES"] = 4

    _, row = upload(client, app, user_id, "too-big.txt", b"12345")
    assert row is None
    assert count(app, "SELECT COUNT(*) FROM files") == 0
    assert one(app, "SELECT used_bytes FROM users WHERE id = ?",
               (user_id,))["used_bytes"] == 0

    _, row = upload(client, app, user_id, "fits.txt", b"1234")
    assert row is not None
    assert one(app, "SELECT used_bytes FROM users WHERE id = ?",
               (user_id,))["used_bytes"] == 4


def test_upload_rejects_request_over_max_content_length(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    app.config["MAX_CONTENT_LENGTH"] = 4

    response, row = upload(client, app, user_id, "big.txt", b"1234567890")
    assert response.status_code == 413
    assert row is None


def test_upload_into_own_folder_and_reject_foreign_folder(client, app):
    user_id = make_user(app)
    other_id = make_user(app, username="other")
    folder_id = insert_folder(app, user_id, "Docs")
    foreign_folder = insert_folder(app, other_id, "Foreign")
    sign_in(client, user_id)

    _, row = upload(client, app, user_id, "in-folder.txt", b"data", folder_id)
    assert row is not None
    assert row["folder_id"] == folder_id

    before = count(app, "SELECT COUNT(*) FROM files")
    response, row = upload(
        client, app, user_id, "cross.txt", b"data", foreign_folder
    )
    assert response.status_code == 404
    assert count(app, "SELECT COUNT(*) FROM files") == before

    sign_in(client, other_id)
    assert client.get(f"/folders/{folder_id}").status_code == 404


def test_download_returns_exact_bytes_and_filename(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    _, row = upload(client, app, user_id, "notes.txt", b"payload-bytes")

    response = client.get(f"/files/{row['id']}/download")
    assert response.status_code == 200
    assert response.data == b"payload-bytes"
    assert "notes.txt" in response.headers["Content-Disposition"]
    assert response.headers["Content-Type"].startswith("text/plain")


def test_download_foreign_deleted_and_missing_files(client, app):
    owner_id = make_user(app, username="owner")
    other_id = make_user(app, username="other")
    sign_in(client, owner_id)
    _, row = upload(client, app, owner_id, "notes.txt", b"data")

    sign_in(client, other_id)
    assert client.get(f"/files/{row['id']}/download").status_code == 404

    sign_in(client, owner_id)
    form_post(client, f"/files/{row['id']}/delete")
    assert client.get(f"/files/{row['id']}/download").status_code == 404

    active_id, _, path = insert_file(app, owner_id, "missing.txt", b"gone")
    path.unlink()
    response = client.get(f"/files/{active_id}/download")
    assert response.status_code == 302
    assert "/files/" in response.headers["Location"]


def test_unsafe_stored_filename_is_rejected_without_leakage(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    file_id, stored, _ = insert_file(app, user_id)
    secret = physical_path(app, user_id, "secret.txt")
    secret.write_bytes(b"do-not-leak")
    connection = database.connect(app.config["DATABASE"])
    try:
        connection.execute(
            "UPDATE files SET stored_filename = ? WHERE id = ?",
            ("../../secret.txt", file_id),
        )
        connection.commit()
    finally:
        connection.close()

    response = client.get(f"/files/{file_id}/download")
    assert response.status_code == 404
    assert b"do-not-leak" not in response.data
    assert client.get(f"/api/files/{file_id}/versions").status_code == 404


def test_rename_and_move_file_validation(client, app):
    user_id = make_user(app)
    folder_id = insert_folder(app, user_id, "Docs")
    foreign_folder = insert_folder(app, make_user(app, "other"), "Foreign")
    sign_in(client, user_id)
    _, row = upload(client, app, user_id, "notes.txt", b"data")

    form_post(client, f"/files/{row['id']}/rename", name="evil.exe")
    assert fetch_file(app, row["id"])["original_filename"] == "notes.txt"

    form_post(client, f"/files/{row['id']}/rename", name="renamed.md")
    assert fetch_file(app, row["id"])["original_filename"] == "renamed.md"

    form_post(client, f"/files/{row['id']}/move", folder_id=folder_id)
    assert fetch_file(app, row["id"])["folder_id"] == folder_id

    response = form_post(
        client, f"/files/{row['id']}/move", folder_id=foreign_folder
    )
    assert response.status_code == 404
    assert fetch_file(app, row["id"])["folder_id"] == folder_id

    form_post(client, f"/files/{row['id']}/move", folder_id="")
    assert fetch_file(app, row["id"])["folder_id"] is None


# ---------------------------------------------------------------------------
# Folders and listing
# ---------------------------------------------------------------------------

def test_folder_create_rename_move_and_duplicate_rules(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)

    form_post(client, "/folders", name="Docs")
    root = one(app, "SELECT * FROM folders WHERE name = 'Docs'")
    assert root["parent_id"] is None

    form_post(client, "/folders", name="Docs")
    assert count(app, "SELECT COUNT(*) FROM folders") == 1

    form_post(client, "/folders", name="Child", parent_id=root["id"])
    form_post(client, "/folders", name="Sibling", parent_id=root["id"])
    child = one(app, "SELECT * FROM folders WHERE name = 'Child'")
    assert child["parent_id"] == root["id"]

    form_post(client, f"/folders/{child['id']}/rename", name="Sibling")
    assert one(app, "SELECT name FROM folders WHERE id = ?",
               (child["id"],))["name"] == "Child"

    form_post(client, f"/folders/{child['id']}/rename", name="Renamed")
    assert one(app, "SELECT name FROM folders WHERE id = ?",
               (child["id"],))["name"] == "Renamed"

    form_post(client, f"/folders/{child['id']}/move", parent_id="")
    assert one(app, "SELECT parent_id FROM folders WHERE id = ?",
               (child["id"],))["parent_id"] is None


def test_folder_cannot_move_into_itself_or_descendant(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    form_post(client, "/folders", name="A")
    a = one(app, "SELECT * FROM folders WHERE name = 'A'")
    form_post(client, "/folders", name="B", parent_id=a["id"])
    b = one(app, "SELECT * FROM folders WHERE name = 'B'")

    form_post(client, f"/folders/{a['id']}/move", parent_id=a["id"])
    assert one(app, "SELECT parent_id FROM folders WHERE id = ?",
               (a["id"],))["parent_id"] is None

    form_post(client, f"/folders/{a['id']}/move", parent_id=b["id"])
    assert one(app, "SELECT parent_id FROM folders WHERE id = ?",
               (a["id"],))["parent_id"] is None


def test_folder_and_file_listing_are_owner_scoped(client, app):
    owner_id = make_user(app, username="owner")
    other_id = make_user(app, username="other")
    folder_id = insert_folder(app, owner_id, "OwnerDocs")
    insert_file(app, owner_id, "owner-file.txt", b"a", folder_id=folder_id)
    insert_folder(app, other_id, "OtherDocs")
    insert_file(app, other_id, "other-file.txt", b"b")

    sign_in(client, other_id)
    response = client.get("/files")
    text = response.get_data(as_text=True)
    assert "other-file.txt" in text
    assert "owner-file.txt" not in text
    assert "OwnerDocs" not in text

    assert client.get(f"/folders/{folder_id}").status_code == 404
    assert client.get(f"/files?tag=9999").status_code == 200


def test_folder_listing_shows_only_direct_children(client, app):
    user_id = make_user(app)
    parent = insert_folder(app, user_id, "Parent")
    child = insert_folder(app, user_id, "Child", parent_id=parent)
    insert_file(app, user_id, "root.txt", b"r")
    insert_file(app, user_id, "nested.txt", b"n", folder_id=parent)

    sign_in(client, user_id)
    text = client.get(f"/folders/{parent}").get_data(as_text=True)
    assert "nested.txt" in text
    assert "root.txt" not in text
    assert "Child" in text
    assert client.get(f"/folders/{child}").status_code == 200


def test_search_escapes_like_wildcards(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    insert_file(app, user_id, "a_b.txt", b"x")
    insert_file(app, user_id, "axb.txt", b"y")

    text = client.get("/files?search=a_b").get_data(as_text=True)
    assert "a_b.txt" in text
    assert "axb.txt" not in text


# ---------------------------------------------------------------------------
# Tags
# ---------------------------------------------------------------------------

def test_tag_create_assign_filter_and_remove(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    file_id, _, _ = insert_file(app, user_id, "tagged.txt", b"x")
    other_id, _, _ = insert_file(app, user_id, "plain.txt", b"y")

    form_post(client, "/tags", name="work")
    tag = one(app, "SELECT * FROM tags WHERE name = 'work'")
    form_post(client, "/tags", name="work")
    assert count(app, "SELECT COUNT(*) FROM tags") == 1

    form_post(client, f"/files/{file_id}/tags", tag_id=tag["id"])
    form_post(client, f"/files/{file_id}/tags", tag_id=tag["id"])
    assert count(app, "SELECT COUNT(*) FROM file_tags") == 1

    text = client.get(f"/files?tag={tag['id']}").get_data(as_text=True)
    assert "tagged.txt" in text
    assert "plain.txt" not in text

    form_post(client, f"/files/{file_id}/tags/{tag['id']}/delete")
    assert count(app, "SELECT COUNT(*) FROM file_tags") == 0


def test_tags_and_links_enforce_ownership_and_limits(client, app):
    owner_id = make_user(app, username="owner")
    other_id = make_user(app, username="other")
    file_id, _, _ = insert_file(app, owner_id, "owner.txt", b"x")
    other_tag = insert_tag(app, other_id, "foreign")
    sign_in(client, owner_id)

    response = form_post(
        client, f"/files/{file_id}/tags", tag_id=other_tag
    )
    assert response.status_code == 404
    assert count(app, "SELECT COUNT(*) FROM file_tags") == 0

    form_post(client, "/tags", name="x" * 51)
    assert count(
        app, "SELECT COUNT(*) FROM tags WHERE length(name) > 50"
    ) == 0

    form_post(client, "/tags", name="valid")
    tag = one(app, "SELECT * FROM tags WHERE name = 'valid'")
    sign_in(client, other_id)
    response = form_post(
        client, f"/files/{file_id}/tags", tag_id=tag["id"]
    )
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Versioning and backup verification
# ---------------------------------------------------------------------------

def test_version_listing_and_successful_restore(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    _, row = upload(client, app, user_id, "notes.txt", b"original")
    version = versions(app, row["id"])[0]

    response = client.get(f"/api/files/{row['id']}/versions")
    assert response.status_code == 200
    body = response.get_json()
    assert body["versions"][0]["is_current"] is True
    assert body["versions"][0]["checksum_status"] == "ok"
    assert body["versions"][1]["id"] == version["id"]
    assert body["versions"][1]["backup_status"] == "backed_up"

    response = api_post(
        client, f"/api/files/{row['id']}/versions/{version['id']}/restore"
    )
    assert response.status_code == 200
    assert physical_path(
        app, user_id, fetch_file(app, row["id"])["stored_filename"]
    ).read_bytes() == b"original"
    assert len(versions(app, row["id"])) == 2
    assert count(
        app,
        "SELECT COUNT(*) FROM backup_checks WHERE file_version_id = ? "
        "AND status = 'ok'",
        (version["id"],),
    ) == 1
    assert len(audit_entries(app, "file_version_restored")) == 1

    body = client.get(f"/api/files/{row['id']}/versions").get_json()
    restored = [v for v in body["versions"] if v["id"] == version["id"]][0]
    assert restored["is_restored"] is True


def test_restore_rejects_damaged_and_missing_backups(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    _, row = upload(client, app, user_id, "notes.txt", b"original")
    version = versions(app, row["id"])[0]
    backup = backup_dir(app, user_id, row["id"]) / version["backup_path"].split(
        "/")[-1]

    backup.write_bytes(b"tampered")
    response = api_post(
        client, f"/api/files/{row['id']}/versions/{version['id']}/restore"
    )
    assert response.status_code == 400
    assert physical_path(
        app, user_id, fetch_file(app, row["id"])["stored_filename"]
    ).read_bytes() == b"original"
    assert count(
        app,
        "SELECT COUNT(*) FROM backup_checks WHERE file_version_id = ? "
        "AND status = 'damaged'",
        (version["id"],),
    ) == 1

    backup.unlink()
    response = api_post(
        client, f"/api/files/{row['id']}/versions/{version['id']}/restore"
    )
    assert response.status_code == 400
    assert count(
        app,
        "SELECT COUNT(*) FROM backup_checks WHERE file_version_id = ? "
        "AND status = 'missing'",
        (version["id"],),
    ) == 1


def test_restore_rejects_foreign_missing_and_deleted_targets(client, app):
    owner_id = make_user(app, username="owner")
    other_id = make_user(app, username="other")
    sign_in(client, owner_id)
    _, row = upload(client, app, owner_id, "notes.txt", b"original")
    version = versions(app, row["id"])[0]

    sign_in(client, other_id)
    response = api_post(
        client, f"/api/files/{row['id']}/versions/{version['id']}/restore"
    )
    assert response.status_code == 404

    sign_in(client, owner_id)
    response = api_post(
        client, f"/api/files/{row['id']}/versions/99999/restore"
    )
    assert response.status_code == 404

    form_post(client, f"/files/{row['id']}/delete")
    response = api_post(
        client, f"/api/files/{row['id']}/versions/{version['id']}/restore"
    )
    assert response.status_code == 400


def test_restore_updates_used_bytes_after_out_of_band_change(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    _, row = upload(client, app, user_id, "notes.txt", b"0123456789")
    version = versions(app, row["id"])[0]

    stored = fetch_file(app, row["id"])["stored_filename"]
    physical_path(app, user_id, stored).write_bytes(b"xyz")
    execute = database.connect(app.config["DATABASE"])
    try:
        execute.execute(
            "UPDATE files SET size_bytes = 3, checksum_sha256 = ? "
            "WHERE id = ?",
            (hashlib.sha256(b"xyz").hexdigest(), row["id"]),
        )
        execute.execute(
            "UPDATE users SET used_bytes = 3 WHERE id = ?", (user_id,)
        )
        execute.commit()
    finally:
        execute.close()

    response = api_post(
        client, f"/api/files/{row['id']}/versions/{version['id']}/restore"
    )
    assert response.status_code == 200
    assert fetch_file(app, row["id"])["size_bytes"] == 10
    assert one(app, "SELECT used_bytes FROM users WHERE id = ?",
               (user_id,))["used_bytes"] == 10
    assert_used_bytes_consistent(app, user_id)


def test_version_retention_is_capped_at_five(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    _, row = upload(client, app, user_id, "notes.txt", b"original")
    version = versions(app, row["id"])[0]

    for _ in range(6):
        response = api_post(
            client, f"/api/files/{row['id']}/versions/{version['id']}/restore"
        )
        assert response.status_code == 200

    assert count(
        app, "SELECT COUNT(*) FROM file_versions WHERE file_id = ?",
        (row["id"],),
    ) == 5
    assert len(audit_entries(app, "file_version_restored")) == 6
    files = list(backup_dir(app, user_id, row["id"]).glob("*"))
    assert len(files) == 5
