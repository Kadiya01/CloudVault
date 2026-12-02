"""CloudVault Stage 7 administration APIs and pages.

Phase 1 provides read-only metrics, a searchable/paginated user directory and
user detail views. Phase 2 adds administrator-led account creation and updates
to account status, role and quota. Every mutation records an audit entry in the
same transaction and is guarded by server-side administrator protections.

All API handlers derive identity from the authenticated session and require an
active administrator role. Responses expose only the account fields needed by
the admin frontend; password hashes are never returned.
"""

import json
import os
import re
import shutil
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path

from flask import Blueprint, current_app, g, jsonify, render_template, request

from . import audit, database
from .auth import (
    admin_required,
    create_user,
    user_exists,
    validate_registration,
)
from .files import _effective_quota
from .shares import _share_state
from .versions import _verify_version

bp = Blueprint("admin", __name__)
DEFAULT_PER_PAGE = 20
MAX_PER_PAGE = 100
RECENT_FAILED_LOGIN_HOURS = 24
# SQLite stores INTEGER values as signed 64-bit; rejecting larger values keeps
# quota_bytes inside the range the schema can store.
MAX_SQLITE_INTEGER = 9223372036854775807
USER_CREATED_ACTION = "admin_user_created"
SESSION_ID_RE = re.compile(r"^[0-9a-f]{32}$")
UPDATABLE_FIELDS = frozenset({"is_active", "role", "quota_bytes"})
FIELD_ACTIONS = {
    "role": "admin_user_role_changed",
    "quota_bytes": "admin_user_quota_changed",
}


def admin_api_required(view):
    """Require an authenticated administrator and return JSON on failure."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            return jsonify(error="Authentication required."), 401
        if g.user["role"] != "admin":
            return jsonify(error="Administrator access required."), 403
        return view(*args, **kwargs)

    return wrapped


def _escape_like(value):
    return (
        "%"
        + value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        + "%"
    )


def _user_payload(row):
    return {
        "id": row["id"],
        "username": row["username"],
        "email": row["email"],
        "role": row["role"],
        "is_active": bool(row["is_active"]),
        "quota_bytes": row["quota_bytes"],
        "effective_quota_bytes": _effective_quota(row),
        "used_bytes": row["used_bytes"],
        "created_at": row["created_at"],
    }


def _parse_quota_bytes(value):
    """Validate a requested quota; ``0`` means "use the configured default"."""
    if value is None:
        return 0, None
    if isinstance(value, bool) or not isinstance(value, int):
        return None, "quota_bytes must be a non-negative integer."
    if value < 0 or value > MAX_SQLITE_INTEGER:
        return None, "quota_bytes is out of range."
    return value, None


def _parse_account_status(value):
    if isinstance(value, bool):
        return int(value), None
    if isinstance(value, int) and value in (0, 1):
        return value, None
    return None, "is_active must be a boolean or 0/1."


def _parse_role(value):
    if isinstance(value, str) and value in {"user", "admin"}:
        return value, None
    return None, "role must be 'user' or 'admin'."


def _parse_update_quota(value):
    if isinstance(value, bool) or not isinstance(value, int):
        return None, "quota_bytes must be a non-negative integer."
    if value < 0 or value > MAX_SQLITE_INTEGER:
        return None, "quota_bytes is out of range."
    return value, None


def _parse_page_value(name, default=None, maximum=None):
    raw = request.args.get(name)
    if raw is None or not raw.strip():
        return default, None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None, f"Invalid {name} value."
    if value < 1:
        return None, f"{name} must be at least 1."
    if maximum is not None and value > maximum:
        value = maximum
    return value, None


@bp.get("/api/admin/overview")
@admin_api_required
def overview():
    connection = database.get_db()

    users = connection.execute(
        "SELECT COUNT(*) AS total, "
        "COALESCE(SUM(CASE WHEN is_active = 1 THEN 1 ELSE 0 END), 0) AS active, "
        "COALESCE(SUM(CASE WHEN is_active = 0 THEN 1 ELSE 0 END), 0) AS disabled, "
        "COALESCE(SUM(CASE WHEN role = 'admin' THEN 1 ELSE 0 END), 0) AS admins "
        "FROM users"
    ).fetchone()

    files = connection.execute(
        "SELECT "
        "COALESCE(SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END), 0) AS active, "
        "COALESCE(SUM(CASE WHEN status = 'deleted' THEN 1 ELSE 0 END), 0) AS deleted, "
        "COALESCE(SUM(size_bytes), 0) AS storage_used_bytes "
        "FROM files"
    ).fetchone()

    share_stats = {"active": 0, "expired": 0, "revoked": 0, "unavailable": 0}
    share_rows = connection.execute(
        "SELECT s.id, s.token, s.expires_at, s.revoked, "
        "s.user_id AS share_owner_id, f.status AS file_status, "
        "f.stored_filename, f.user_id AS file_owner_id "
        "FROM shares s JOIN files f ON f.id = s.file_id"
    )
    for row in share_rows:
        state = _share_state(row)
        if state is None:
            share_stats["active"] += 1
        elif state == "expired":
            share_stats["expired"] += 1
        elif state == "revoked":
            share_stats["revoked"] += 1
        else:
            share_stats["unavailable"] += 1

    backups = {"total": 0, "verified": 0, "damaged": 0, "missing": 0}
    version_rows = connection.execute(
        "SELECT fv.id, fv.file_id, fv.backup_path, fv.checksum_sha256, "
        "fv.size_bytes, f.user_id AS owner_user_id "
        "FROM file_versions fv JOIN files f ON f.id = fv.file_id"
    )
    for version in version_rows:
        backups["total"] += 1
        status = _verify_version(
            connection,
            version,
            version["owner_user_id"],
            version["file_id"],
            record=False,
        )
        if status == "ok":
            backups["verified"] += 1
        elif status == "damaged":
            backups["damaged"] += 1
        else:
            backups["missing"] += 1

    cutoff = (
        datetime.now(timezone.utc) - timedelta(hours=RECENT_FAILED_LOGIN_HOURS)
    ).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    recent_failed_logins = connection.execute(
        "SELECT COUNT(*) FROM login_attempts "
        "WHERE success = 0 AND attempted_at >= ?",
        (cutoff,),
    ).fetchone()[0]

    return jsonify(
        data={
            "users": {
                "total": users["total"],
                "active": users["active"],
                "disabled": users["disabled"],
                "admins": users["admins"],
            },
            "files": {
                "active": files["active"],
                "deleted": files["deleted"],
                "storage_used_bytes": files["storage_used_bytes"],
            },
            "shares": share_stats,
            "backups": backups,
            "security": {
                "recent_failed_logins": recent_failed_logins,
            },
        }
    )


@bp.get("/api/admin/users")
@admin_api_required
def users():
    page, error = _parse_page_value("page", default=1)
    if error:
        return jsonify(error=error), 400
    per_page, error = _parse_page_value(
        "per_page", default=DEFAULT_PER_PAGE, maximum=MAX_PER_PAGE
    )
    if error:
        return jsonify(error=error), 400

    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip().lower()
    role = request.args.get("role", "").strip().lower()

    if status not in {"", "active", "disabled"}:
        return jsonify(error="Invalid status filter."), 400
    if role not in {"", "user", "admin"}:
        return jsonify(error="Invalid role filter."), 400

    conditions = []
    params = []
    if search:
        pattern = _escape_like(search)
        conditions.append(
            "(lower(username) LIKE ? ESCAPE '\\' "
            "OR lower(email) LIKE ? ESCAPE '\\')"
        )
        params.extend([pattern, pattern])
    if status == "active":
        conditions.append("is_active = 1")
    elif status == "disabled":
        conditions.append("is_active = 0")
    if role:
        conditions.append("role = ?")
        params.append(role)

    where_clause = ""
    if conditions:
        where_clause = " WHERE " + " AND ".join(conditions)

    connection = database.get_db()
    total = connection.execute(
        "SELECT COUNT(*) FROM users" + where_clause,
        params,
    ).fetchone()[0]

    offset = (page - 1) * per_page
    rows = connection.execute(
        "SELECT id, username, email, role, is_active, quota_bytes, used_bytes, "
        "created_at FROM users" + where_clause
        + " ORDER BY lower(username), id LIMIT ? OFFSET ?",
        [*params, per_page, offset],
    ).fetchall()

    pages = (total + per_page - 1) // per_page if total else 0
    return jsonify(
        data={
            "users": [_user_payload(row) for row in rows],
            "pagination": {
                "page": page,
                "per_page": per_page,
                "total": total,
                "pages": pages,
            },
        }
    )


@bp.get("/api/admin/users/<int:user_id>")
@admin_api_required
def user_detail(user_id):
    if user_id <= 0:
        return jsonify(error="User not found."), 404

    row = database.get_db().execute(
        "SELECT id, username, email, role, is_active, quota_bytes, used_bytes, "
        "created_at FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    if row is None:
        return jsonify(error="User not found."), 404
    return jsonify(data={"user": _user_payload(row)})


@bp.post("/api/admin/users")
@admin_api_required
def create_user_account():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error="A JSON request body is required."), 400

    username = payload.get("username")
    email = payload.get("email")
    password = payload.get("password")
    if not all(isinstance(value, str) for value in (username, email, password)):
        return jsonify(error="Username, email and password are required."), 400
    username = username.strip()
    email = email.strip().lower()

    quota_bytes, error = _parse_quota_bytes(payload.get("quota_bytes", 0))
    if error:
        return jsonify(error=error), 400

    errors = validate_registration(username, email, password, password)
    if errors:
        return jsonify(error=" ".join(errors)), 400

    connection = database.get_db()
    try:
        # Serialise account creation so the duplicate check and audit record
        # cannot interleave with another writer.
        connection.execute("BEGIN IMMEDIATE")
        if user_exists(connection, username, email):
            connection.rollback()
            return jsonify(
                error="That username or email address is already registered."
            ), 409

        new_id = create_user(
            connection,
            username,
            email,
            password,
            role="user",
            quota_bytes=quota_bytes,
            commit=False,
        )
        connection.execute(
            "INSERT INTO activity_logs "
            "(user_id, action, entity_type, entity_id, details, ip_address) "
            "VALUES (?, ?, 'user', ?, ?, ?)",
            (
                g.user["id"],
                USER_CREATED_ACTION,
                new_id,
                json.dumps(
                    {
                        "username": username,
                        "email": email,
                        "role": "user",
                        "quota_bytes": quota_bytes,
                    },
                    separators=(",", ":"),
                ),
                request.remote_addr,
            ),
        )
        connection.commit()
    except sqlite3.IntegrityError:
        connection.rollback()
        return jsonify(
            error="That username or email address is already registered."
        ), 409
    except sqlite3.Error:
        connection.rollback()
        return jsonify(error="Unable to create the user account."), 500

    row = connection.execute(
        "SELECT id, username, email, role, is_active, quota_bytes, used_bytes, "
        "created_at FROM users WHERE id = ?",
        (new_id,),
    ).fetchone()
    return jsonify(data={"user": _user_payload(row)}), 201


@bp.patch("/api/admin/users/<int:user_id>")
@admin_api_required
def update_user_account(user_id):
    if user_id <= 0:
        return jsonify(error="User not found."), 404

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error="A JSON request body is required."), 400
    if not payload:
        return jsonify(error="At least one field must be supplied."), 400

    unknown = set(payload) - UPDATABLE_FIELDS
    if unknown:
        return jsonify(
            error="Unsupported field(s): " + ", ".join(sorted(unknown)) + "."
        ), 400

    updates = {}
    if "is_active" in payload:
        updates["is_active"], error = _parse_account_status(payload["is_active"])
        if error:
            return jsonify(error=error), 400
    if "role" in payload:
        updates["role"], error = _parse_role(payload["role"])
        if error:
            return jsonify(error=error), 400
    if "quota_bytes" in payload:
        updates["quota_bytes"], error = _parse_update_quota(
            payload["quota_bytes"]
        )
        if error:
            return jsonify(error=error), 400

    connection = database.get_db()
    try:
        # Serialise sensitive account changes so protection checks and the
        # audit records cannot interleave with another administrator's write.
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT id, username, email, role, is_active, quota_bytes, "
            "used_bytes, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if row is None:
            connection.rollback()
            return jsonify(error="User not found."), 404

        changed = {}
        for field, new_value in updates.items():
            current = int(row[field]) if field == "is_active" else row[field]
            if current != new_value:
                changed[field] = {"before": current, "after": new_value}

        new_role = updates.get("role", row["role"])
        new_active = updates.get("is_active", row["is_active"])
        acting_admin_id = g.user["id"]

        if user_id == acting_admin_id:
            if new_active == 0:
                connection.rollback()
                return jsonify(
                    error="You cannot disable your own account."
                ), 409
            if new_role != "admin":
                connection.rollback()
                return jsonify(
                    error="You cannot remove your own administrator role."
                ), 409

        was_active_admin = row["role"] == "admin" and row["is_active"] == 1
        will_be_active_admin = new_role == "admin" and new_active == 1
        if was_active_admin and not will_be_active_admin:
            active_admins = connection.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'admin' "
                "AND is_active = 1"
            ).fetchone()[0]
            if active_admins <= 1:
                connection.rollback()
                return jsonify(
                    error="At least one active administrator must remain."
                ), 409

        if changed:
            assignments = ", ".join(f"{field} = ?" for field in changed)
            params = [info["after"] for info in changed.values()]
            params.append(user_id)
            connection.execute(
                "UPDATE users SET " + assignments + ", "
                "updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
                "WHERE id = ?",
                params,
            )
            for field, info in changed.items():
                if field == "is_active":
                    action = (
                        "admin_user_enabled"
                        if info["after"] == 1
                        else "admin_user_disabled"
                    )
                else:
                    action = FIELD_ACTIONS[field]
                connection.execute(
                    "INSERT INTO activity_logs "
                    "(user_id, action, entity_type, entity_id, details, "
                    "ip_address) VALUES (?, ?, 'user', ?, ?, ?)",
                    (
                        acting_admin_id,
                        action,
                        user_id,
                        json.dumps(
                            {
                                "username": row["username"],
                                "field": field,
                                "before": info["before"],
                                "after": info["after"],
                            },
                            separators=(",", ":"),
                        ),
                        request.remote_addr,
                    ),
                )
        connection.commit()
    except sqlite3.IntegrityError:
        connection.rollback()
        return jsonify(
            error="The update violates an account constraint."
        ), 400
    except sqlite3.Error:
        connection.rollback()
        return jsonify(error="Unable to update the user account."), 500

    row = connection.execute(
        "SELECT id, username, email, role, is_active, quota_bytes, used_bytes, "
        "created_at FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    return jsonify(data={"user": _user_payload(row), "changed": changed})


def _safe_owned_directory(config_key, user_id):
    """Resolve a per-user storage/backup directory without following symlinks."""
    root = Path(current_app.config[config_key]).resolve()
    raw = root / str(user_id)
    if raw.is_symlink():
        raise ValueError("Owned object directory must not be a symbolic link.")
    candidate = raw.resolve()
    if candidate.parent != root:
        raise ValueError("Owned object directory is outside its storage root.")
    return candidate


def _safe_upload_session_directory(upload_id):
    if not SESSION_ID_RE.fullmatch(upload_id or ""):
        raise ValueError("Upload session identifier is invalid.")
    root = Path(current_app.config["TEMPORARY_UPLOADS_DIR"]).resolve()
    raw = root / upload_id
    if raw.is_symlink():
        raise ValueError("Upload session directory must not be a symbolic link.")
    candidate = raw.resolve()
    if candidate.parent != root:
        raise ValueError("Upload session directory escaped its root.")
    return candidate


def _deletion_physical_paths(connection, user_id):
    """Return existing storage/backup/session directories owned by ``user_id``."""
    paths = []
    session_ids = connection.execute(
        "SELECT upload_id FROM upload_sessions WHERE user_id = ?", (user_id,)
    ).fetchall()
    for row in session_ids:
        candidate = _safe_upload_session_directory(row["upload_id"])
        if candidate.exists():
            paths.append(candidate)
    for key in ("STORAGE_DIR", "BACKUP_DIR"):
        candidate = _safe_owned_directory(key, user_id)
        if candidate.exists():
            paths.append(candidate)
    return list(dict.fromkeys(paths))


def _deletion_summary(connection, user_id, user_row):
    def scalar(sql, params=(user_id,)):
        return connection.execute(sql, params).fetchone()[0]

    return {
        "target_id": user_id,
        "target_username": user_row["username"],
        "files": scalar("SELECT COUNT(*) FROM files WHERE user_id = ?"),
        "file_versions": scalar(
            "SELECT COUNT(*) FROM file_versions v JOIN files f ON f.id = v.file_id "
            "WHERE f.user_id = ?"
        ),
        "folders": scalar("SELECT COUNT(*) FROM folders WHERE user_id = ?"),
        "tags": scalar("SELECT COUNT(*) FROM tags WHERE user_id = ?"),
        "shares": scalar("SELECT COUNT(*) FROM shares WHERE user_id = ?"),
        "upload_sessions": scalar(
            "SELECT COUNT(*) FROM upload_sessions WHERE user_id = ?"
        ),
        "used_bytes": user_row["used_bytes"],
    }


def _quarantine_paths(paths):
    """Atomically move owned files/directories aside for rollback safety."""
    moved = []
    try:
        for path in paths:
            if path.is_symlink():
                raise ValueError("Refusing to remove a symbolic link.")
            if not path.exists():
                continue
            quarantined = path.with_name(path.name + ".deleting-" + uuid.uuid4().hex)
            os.replace(path, quarantined)
            moved.append((path, quarantined))
        return moved
    except Exception:
        _restore_quarantine(moved)
        raise


def _restore_quarantine(moved):
    for original, quarantined in reversed(moved):
        try:
            if quarantined.exists():
                os.replace(quarantined, original)
        except OSError:
            current_app.logger.exception(
                "Could not restore quarantined account object: %s", original
            )


def _purge_quarantine(moved):
    """Remove quarantined objects after commit; return the failure count."""
    failures = 0
    for _, quarantined in moved:
        try:
            if quarantined.is_symlink():
                quarantined.unlink()
            elif quarantined.is_dir():
                shutil.rmtree(quarantined)
            else:
                quarantined.unlink()
        except OSError:
            failures += 1
            current_app.logger.exception(
                "Could not purge quarantined account object: %s", quarantined
            )
    return failures


@bp.delete("/api/admin/users/<int:user_id>")
@admin_api_required
def delete_user_account(user_id):
    if user_id <= 0:
        return jsonify(error="User not found."), 404

    connection = database.get_db()
    moved = []
    try:
        connection.execute("BEGIN IMMEDIATE")

        # Revalidate the acting administrator while the write lock is held so a
        # concurrent deletion cannot leave the system without an administrator.
        actor = connection.execute(
            "SELECT id, role, is_active FROM users WHERE id = ?", (g.user["id"],)
        ).fetchone()
        if actor is None or actor["is_active"] != 1 or actor["role"] != "admin":
            connection.rollback()
            return jsonify(error="Administrator access required."), 403

        row = connection.execute(
            "SELECT id, username, email, role, is_active, used_bytes "
            "FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if row is None:
            connection.rollback()
            return jsonify(error="User not found."), 404
        if user_id == g.user["id"]:
            connection.rollback()
            return jsonify(
                error="You cannot delete your own account."
            ), 409
        if row["role"] == "admin" and row["is_active"] == 1:
            active_admins = connection.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1"
            ).fetchone()[0]
            if active_admins <= 1:
                connection.rollback()
                return jsonify(
                    error="At least one active administrator must remain."
                ), 409

        summary = _deletion_summary(connection, user_id, row)
        paths = _deletion_physical_paths(connection, user_id)
        moved = _quarantine_paths(paths)

        audit.record_activity(
            connection,
            g.user["id"],
            "admin_user_deleted",
            "user",
            user_id,
            summary,
        )
        connection.execute("DELETE FROM users WHERE id = ?", (user_id,))
        connection.commit()
    except sqlite3.Error:
        connection.rollback()
        _restore_quarantine(moved)
        current_app.logger.exception("Account deletion failed for user %s", user_id)
        return jsonify(error="Unable to delete the user account."), 500
    except (OSError, ValueError):
        connection.rollback()
        _restore_quarantine(moved)
        current_app.logger.exception(
            "Account deletion could not safely remove owned objects for user %s",
            user_id,
        )
        return jsonify(
            error="Account deletion could not be completed safely."
        ), 500

    cleanup_failures = _purge_quarantine(moved)
    if cleanup_failures:
        try:
            audit.record_activity(
                connection,
                g.user["id"],
                "admin_user_delete_cleanup_failed",
                "user",
                user_id,
                {
                    "target_username": row["username"],
                    "cleanup_failures": cleanup_failures,
                },
            )
            connection.commit()
        except sqlite3.Error:
            connection.rollback()
            current_app.logger.exception(
                "Could not record account cleanup failure for user %s", user_id
            )

    return jsonify(
        success=True,
        message=(
            "User account deleted."
            if not cleanup_failures
            else "User account deleted; some physical objects could not be removed."
        ),
        deleted_user={
            "id": user_id,
            "username": row["username"],
            "email": row["email"],
        },
        summary=summary,
        cleanup_complete=cleanup_failures == 0,
        cleanup_failures=cleanup_failures,
    )


@bp.get("/admin/users")
@admin_required
def users_page():
    return render_template("admin_users.html")


@bp.get("/admin/users/<int:user_id>")
@admin_required
def user_detail_page(user_id):
    return render_template("admin_user_detail.html")
