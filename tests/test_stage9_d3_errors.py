"""Stage 9 D3: unexpected database failures on JSON APIs return safe JSON."""

from stage8_helpers import (
    api_post,
    audit_entries,
    count,
    execute,
    form_post,
    insert_file,
    iso,
    make_user,
    one,
    physical_path,
    sign_in,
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


def _assert_safe_json(response, expected_status=500):
    assert response.status_code == expected_status
    assert response.is_json
    body = response.get_json()
    assert isinstance(body.get("error"), str) and body["error"]
    text = response.get_data(as_text=True)
    for secret in ("INSERT", "sqlite", "Traceback", "storage", "backup", "C:\\"):
        assert secret not in text
    return body


def test_share_creation_db_failure_is_json_and_rolls_back(client, app):
    user_id = make_user(app)
    file_id, _, _ = insert_file(app, user_id, "share.txt", b"data")
    sign_in(client, user_id)
    _fail_on_action(app, "share_created", "fail_share_audit_d3")
    try:
        response = api_post(
            client,
            "/api/shares",
            {"file_id": file_id, "expires_at": iso(days=1)},
        )
    finally:
        _drop_trigger(app, "fail_share_audit_d3")

    _assert_safe_json(response)
    assert count(app, "SELECT COUNT(*) FROM shares") == 0
    assert audit_entries(app, "share_created") == []


def test_share_revoke_db_failure_is_json_and_rolls_back(client, app):
    user_id = make_user(app)
    file_id, _, _ = insert_file(app, user_id)
    execute(
        app,
        "INSERT INTO shares (file_id, user_id, token, expires_at) "
        "VALUES (?, ?, ?, ?)",
        (file_id, user_id, "a" * 32, iso(days=1)),
    )
    share_id = one(app, "SELECT id FROM shares")["id"]
    sign_in(client, user_id)
    _fail_on_action(app, "share_revoked", "fail_share_revoke_d3")
    try:
        response = api_post(client, f"/api/shares/{share_id}/revoke")
    finally:
        _drop_trigger(app, "fail_share_revoke_d3")

    _assert_safe_json(response)
    assert one(app, "SELECT revoked FROM shares WHERE id = ?", (share_id,))["revoked"] == 0


def test_recycle_permanent_delete_db_failure_is_json_and_restores_objects(client, app):
    user_id = make_user(app)
    file_id, _, path = insert_file(
        app, user_id, "gone.txt", b"payload", status="deleted",
        deleted_at=iso(days=-1),
    )
    sign_in(client, user_id)
    _fail_on_action(app, "file_permanently_deleted", "fail_recycle_delete_d3")
    try:
        response = api_post(client, f"/api/recycle-bin/files/{file_id}/delete")
    finally:
        _drop_trigger(app, "fail_recycle_delete_d3")

    _assert_safe_json(response)
    assert count(app, "SELECT COUNT(*) FROM files WHERE id = ?", (file_id,)) == 1
    assert path.is_file() and path.read_bytes() == b"payload"
    assert audit_entries(app, "file_permanently_deleted") == []


def test_html_routes_are_not_converted_to_json(client, app):
    user_id = make_user(app)
    file_id, _, _ = insert_file(app, user_id)
    sign_in(client, user_id)
    _fail_on_action(app, "file_soft_deleted", "fail_soft_delete_d3")
    try:
        response = form_post(client, f"/files/{file_id}/delete")
    finally:
        _drop_trigger(app, "fail_soft_delete_d3")

    assert response.status_code == 302
    assert not response.is_json
    assert one(app, "SELECT status FROM files WHERE id = ?", (file_id,))["status"] == "active"
