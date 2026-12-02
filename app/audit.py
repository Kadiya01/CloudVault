"""Durable activity logging helpers (FR10).

Mutations that require an atomic audit trail call :func:`record_activity` inside
their existing transaction. Read-oriented events (downloads and public share
access) use :func:`try_record_activity`, which never blocks or corrupts the
response when logging fails.

No physical paths or secret share tokens are written to ``activity_logs``.
"""

import json
import sqlite3

from flask import current_app, request


def _client_ip():
    return request.remote_addr if request is not None else None


def record_activity(connection, user_id, action, entity_type=None,
                    entity_id=None, details=None, ip_address=None):
    """Insert one audit row without committing the caller's transaction."""
    payload = None
    if details is not None:
        payload = json.dumps(details, separators=(",", ":"), sort_keys=True)
    connection.execute(
        "INSERT INTO activity_logs "
        "(user_id, action, entity_type, entity_id, details, ip_address) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            user_id,
            action,
            entity_type,
            entity_id,
            payload,
            ip_address if ip_address is not None else _client_ip(),
        ),
    )


def try_record_activity(connection, user_id, action, entity_type=None,
                        entity_id=None, details=None):
    """Best-effort audit for read events.

    Returns ``True`` only when a durable row was committed. A logging failure is
    rolled back and logged server-side; it must never prevent serving a file or
    a public share page.
    """
    try:
        record_activity(
            connection, user_id, action, entity_type, entity_id, details
        )
        connection.commit()
        return True
    except sqlite3.Error:
        try:
            connection.rollback()
        except sqlite3.Error:
            pass
        current_app.logger.exception(
            "Could not record CloudVault activity event: %s", action
        )
        return False
