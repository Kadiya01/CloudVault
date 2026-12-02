"""Shared helpers for the Stage 8 intensive test suite.

All helpers operate on the isolated temporary app/database provided by the
``app`` fixture. They never touch project data or the development database.
"""

import hashlib
import io
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from werkzeug.security import generate_password_hash

from app import database

PASSWORD = "Password123!"
CSRF_TOKEN = "stage8-csrf-token"


# ---------------------------------------------------------------------------
# Users and sessions
# ---------------------------------------------------------------------------

def make_user(app, username="alice", email=None, password=PASSWORD, role="user",
              is_active=1, quota_bytes=0, used_bytes=0):
    email = email or f"{username}@example.com"
    connection = database.connect(app.config["DATABASE"])
    try:
        cursor = connection.execute(
            "INSERT INTO users (username, email, password_hash, role, "
            "is_active, quota_bytes, used_bytes) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                username,
                email,
                # Fast hash: the application's hashing method is irrelevant to
                # these integration tests.
                generate_password_hash(password, method="pbkdf2:sha256:1000"),
                role,
                is_active,
                quota_bytes,
                used_bytes,
            ),
        )
        connection.commit()
        return cursor.lastrowid
    finally:
        connection.close()


def sign_in(client, user_id, csrf=CSRF_TOKEN):
    with client.session_transaction() as session:
        session["user_id"] = user_id
        session["_csrf_token"] = csrf


def new_client(app, user_id):
    client = app.test_client()
    sign_in(client, user_id)
    return client


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------

def connect(app):
    return database.connect(app.config["DATABASE"])


def one(app, sql, params=()):
    connection = connect(app)
    try:
        return connection.execute(sql, params).fetchone()
    finally:
        connection.close()


def all_rows(app, sql, params=()):
    connection = connect(app)
    try:
        return connection.execute(sql, params).fetchall()
    finally:
        connection.close()


def count(app, sql, params=()):
    return one(app, sql, params)[0]


def execute(app, sql, params=()):
    connection = connect(app)
    try:
        cursor = connection.execute(sql, params)
        connection.commit()
        return cursor
    finally:
        connection.close()


def audit_entries(app, action=None):
    if action:
        return all_rows(
            app, "SELECT * FROM activity_logs WHERE action = ? ORDER BY id",
            (action,),
        )
    return all_rows(app, "SELECT * FROM activity_logs ORDER BY id")


def login_attempts(app):
    return all_rows(app, "SELECT * FROM login_attempts ORDER BY id")


# ---------------------------------------------------------------------------
# Timestamps
# ---------------------------------------------------------------------------

def iso(days=0, seconds=0):
    moment = datetime.now(timezone.utc) + timedelta(days=days, seconds=seconds)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


# ---------------------------------------------------------------------------
# Storage helpers
# ---------------------------------------------------------------------------

def storage_dir(app, user_id):
    path = Path(app.config["STORAGE_DIR"]) / str(user_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_physical(app, user_id, stored_name, content):
    path = storage_dir(app, user_id) / stored_name
    path.write_bytes(content)
    return path


def physical_path(app, user_id, stored_name):
    return Path(app.config["STORAGE_DIR"]) / str(user_id) / stored_name


def backup_dir(app, user_id, file_id):
    path = Path(app.config["BACKUP_DIR"]) / str(user_id) / str(file_id)
    return path


def insert_file(app, user_id, filename="notes.txt", content=b"hello",
                folder_id=None, stored_name=None, status="active",
                deleted_at=None):
    stored_name = stored_name or secrets.token_hex(16)
    checksum = hashlib.sha256(content).hexdigest()
    path = write_physical(app, user_id, stored_name, content)
    connection = connect(app)
    try:
        cursor = connection.execute(
            "INSERT INTO files (user_id, folder_id, original_filename, "
            "stored_filename, size_bytes, checksum_sha256, status, deleted_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                user_id, folder_id, filename, stored_name, len(content),
                checksum, status, deleted_at,
            ),
        )
        connection.execute(
            "UPDATE users SET used_bytes = ("
            "SELECT COALESCE(SUM(size_bytes), 0) FROM files WHERE user_id = ?"
            ") WHERE id = ?",
            (user_id, user_id),
        )
        connection.commit()
        return cursor.lastrowid, stored_name, path
    finally:
        connection.close()


def insert_folder(app, user_id, name="Folder", parent_id=None):
    connection = connect(app)
    try:
        cursor = connection.execute(
            "INSERT INTO folders (user_id, parent_id, name) VALUES (?, ?, ?)",
            (user_id, parent_id, name),
        )
        connection.commit()
        return cursor.lastrowid
    finally:
        connection.close()


def insert_tag(app, user_id, name="tag"):
    connection = connect(app)
    try:
        cursor = connection.execute(
            "INSERT INTO tags (user_id, name) VALUES (?, ?)", (user_id, name)
        )
        connection.commit()
        return cursor.lastrowid
    finally:
        connection.close()


def insert_share(app, user_id, file_id, expires_at=None, created_at=None,
                 revoked=0, token=None):
    token = token or secrets.token_urlsafe(32)
    created_at = created_at or iso(days=-1)
    expires_at = expires_at or iso(days=1)
    connection = connect(app)
    try:
        cursor = connection.execute(
            "INSERT INTO shares (file_id, user_id, token, expires_at, revoked, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (file_id, user_id, token, expires_at, revoked, created_at),
        )
        connection.commit()
        return cursor.lastrowid, token
    finally:
        connection.close()


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------

def csrf_headers(request_id=None):
    headers = {"X-CSRF-Token": CSRF_TOKEN, "Accept": "application/json"}
    if request_id:
        headers["Idempotency-Key"] = request_id
    return headers


def upload(client, app, user_id, filename="notes.txt", content=b"hello",
           folder_id=None):
    data = {"csrf_token": CSRF_TOKEN, "file": (io.BytesIO(content), filename)}
    if folder_id:
        data["folder_id"] = str(folder_id)
    response = client.post(
        "/files/upload", data=data, content_type="multipart/form-data"
    )
    row = one(
        app,
        "SELECT * FROM files WHERE user_id = ? ORDER BY id DESC LIMIT 1",
        (user_id,),
    )
    return response, row


def form_post(client, path, **fields):
    fields["csrf_token"] = CSRF_TOKEN
    return client.post(path, data=fields)


def api_post(client, path, payload=None, csrf=CSRF_TOKEN):
    headers = {"Accept": "application/json"}
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return client.post(path, json=payload, headers=headers)


def api_patch(client, path, payload=None, csrf=CSRF_TOKEN, **kwargs):
    headers = {"Accept": "application/json"}
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return client.patch(path, json=payload, headers=headers, **kwargs)


def api_delete(client, path, csrf=CSRF_TOKEN):
    headers = {"Accept": "application/json"}
    if csrf is not None:
        headers["X-CSRF-Token"] = csrf
    return client.delete(path, headers=headers)


def assert_used_bytes_consistent(app, user_id):
    row = one(app, "SELECT used_bytes FROM users WHERE id = ?", (user_id,))
    expected = one(
        app,
        "SELECT COALESCE(SUM(size_bytes), 0) FROM files WHERE user_id = ?",
        (user_id,),
    )[0]
    assert row["used_bytes"] == expected
