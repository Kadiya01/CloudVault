"""Stage 9 D4: normal uploads cannot race past the per-user quota."""

import io
import threading
from pathlib import Path

from stage8_helpers import (
    CSRF_TOKEN,
    count,
    make_user,
    new_client,
    one,
    physical_path,
)


def test_concurrent_normal_uploads_cannot_both_exceed_quota(app, tmp_path):
    user_id = make_user(app, username="racer", quota_bytes=10)

    clients = [new_client(app, user_id), new_client(app, user_id)]
    barrier = threading.Barrier(2)
    results = []
    errors = []

    def do_upload(index):
        try:
            barrier.wait(timeout=10)
            response = clients[index].post(
                "/files/upload",
                data={
                    "csrf_token": CSRF_TOKEN,
                    "file": (io.BytesIO(b"aaaaaa"), "race.txt"),
                },
                content_type="multipart/form-data",
                follow_redirects=True,
            )
            results.append((index, response.status_code, response.get_data(as_text=True)))
        except Exception as exc:  # pragma: no cover - surfaced via assertion
            errors.append(exc)

    threads = [threading.Thread(target=do_upload, args=(index,)) for index in (0, 1)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert not errors
    assert len(results) == 2
    assert all(status == 200 for _, status, _ in results)

    text = " ".join(body for _, _, body in results).lower()
    assert text.count("uploaded") == 1
    assert text.count("would exceed your storage quota") == 1

    assert count(app, "SELECT COUNT(*) FROM files WHERE user_id = ?", (user_id,)) == 1
    assert one(app, "SELECT used_bytes FROM users WHERE id = ?", (user_id,))["used_bytes"] == 6

    user_dir = Path(app.config["STORAGE_DIR"]) / str(user_id)
    stored = [path for path in user_dir.iterdir() if path.is_file()]
    assert len(stored) == 1
    assert stored[0].stat().st_size == 6
    assert physical_path(app, user_id, stored[0].name).read_bytes() == b"aaaaaa"

    temporary = Path(app.config["TEMPORARY_UPLOADS_DIR"])
    assert not list(temporary.glob("*.part"))


def test_single_upload_over_quota_is_rejected_without_objects(app):
    user_id = make_user(app, username="single", quota_bytes=5)
    client = new_client(app, user_id)

    response = client.post(
        "/files/upload",
        data={
            "csrf_token": CSRF_TOKEN,
            "file": (io.BytesIO(b"too-large"), "large.txt"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"quota" in response.data.lower()
    assert count(app, "SELECT COUNT(*) FROM files WHERE user_id = ?", (user_id,)) == 0
    assert one(app, "SELECT used_bytes FROM users WHERE id = ?", (user_id,))["used_bytes"] == 0
    assert not list(Path(app.config["TEMPORARY_UPLOADS_DIR"]).glob("*.part"))
