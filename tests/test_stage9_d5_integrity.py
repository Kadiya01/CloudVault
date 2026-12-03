"""Stage 9 D5: downloads verify stored SHA-256 before serving bytes."""

from stage8_helpers import (
    audit_entries,
    execute,
    insert_file,
    insert_share,
    make_user,
    one,
    physical_path,
    sign_in,
    upload,
)


def test_private_download_rejects_tampered_file(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    _, row = upload(client, app, user_id, "safe.txt", b"original-bytes")
    physical_path(app, user_id, row["stored_filename"]).write_bytes(b"tampered-bytes")

    response = client.get(f"/files/{row['id']}/download")
    assert response.status_code == 302
    assert response.headers["Location"].endswith(f"/files/{row['id']}")
    assert b"tampered-bytes" not in response.data
    assert one(
        app, "SELECT checksum_sha256 FROM files WHERE id = ?", (row["id"],)
    )["checksum_sha256"] == row["checksum_sha256"]
    assert audit_entries(app, "file_downloaded") == []


def test_private_download_rejects_missing_checksum_metadata(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    _, row = upload(client, app, user_id, "safe.txt", b"bytes")
    execute(
        app,
        "UPDATE files SET checksum_sha256 = NULL WHERE id = ?",
        (row["id"],),
    )

    response = client.get(f"/files/{row['id']}/download")
    assert response.status_code == 302
    assert response.headers["Location"].endswith(f"/files/{row['id']}")
    assert b"bytes" not in response.data


def test_public_share_download_rejects_tampered_file(client, app):
    user_id = make_user(app)
    file_id, stored, _ = insert_file(app, user_id, "public.txt", b"public-bytes")
    _, token = insert_share(app, user_id, file_id)
    physical_path(app, user_id, stored).write_bytes(b"replaced-bytes")

    response = client.get(f"/s/{token}/download")
    assert response.status_code == 404
    assert b"replaced-bytes" not in response.data
    assert audit_entries(app, "public_share_downloaded") == []


def test_public_share_download_rejects_missing_file(client, app):
    user_id = make_user(app)
    file_id, stored, _ = insert_file(app, user_id)
    _, token = insert_share(app, user_id, file_id)
    physical_path(app, user_id, stored).unlink()

    assert client.get(f"/s/{token}/download").status_code == 404
    assert audit_entries(app, "public_share_downloaded") == []


def test_public_share_download_rejects_missing_checksum_metadata(client, app):
    user_id = make_user(app)
    file_id, _, _ = insert_file(app, user_id, "public.txt", b"public-bytes")
    execute(
        app,
        "UPDATE files SET checksum_sha256 = NULL WHERE id = ?",
        (file_id,),
    )
    _, token = insert_share(app, user_id, file_id)

    assert client.get(f"/s/{token}/download").status_code == 404


def test_valid_private_and_public_downloads_still_succeed(client, app):
    user_id = make_user(app)
    sign_in(client, user_id)
    _, row = upload(client, app, user_id, "valid.txt", b"valid-bytes")

    response = client.get(f"/files/{row['id']}/download")
    assert response.status_code == 200
    assert response.data == b"valid-bytes"

    file_id, _, _ = insert_file(app, user_id, "shared.txt", b"shared-bytes")
    _, token = insert_share(app, user_id, file_id)
    shared = client.get(f"/s/{token}/download")
    assert shared.status_code == 200
    assert shared.data == b"shared-bytes"
