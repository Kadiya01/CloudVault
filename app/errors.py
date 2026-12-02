"""Consistent JSON failure responses for JSON API requests (Stage 9 D3).

HTML routes keep their normal rendered error pages. Only ``/api/`` requests are
converted to JSON, so browser pages never receive an unexpected JSON body.
"""

import sqlite3

from flask import current_app, g, jsonify, render_template, request

API_PREFIX = "/api/"


def _is_api_request():
    return request.path.startswith(API_PREFIX)


def _rollback_request_connection():
    connection = g.get("db")
    if connection is None:
        return
    try:
        connection.rollback()
    except sqlite3.Error:
        pass


def _safe_error_page():
    return render_template(
        "error.html",
        code=500,
        title="Server error",
        message="The server could not complete that request. Please try again.",
    ), 500


def register_error_handlers(app):
    """Attach API-aware database/500 handlers to the Flask app."""

    @app.errorhandler(sqlite3.Error)
    def handle_database_error(error):
        _rollback_request_connection()
        current_app.logger.exception("Unhandled database error")
        if _is_api_request():
            return jsonify(
                error="A database error occurred. Please try again."
            ), 500
        return _safe_error_page()

    @app.errorhandler(500)
    def handle_internal_error(error):
        _rollback_request_connection()
        original = getattr(error, "original_exception", None)
        if original is not None:
            current_app.logger.error(
                "Unhandled request error: %s", type(original).__name__,
                exc_info=(type(original), original, original.__traceback__),
            )
        if _is_api_request():
            return jsonify(
                error="An unexpected server error occurred. Please try again."
            ), 500
        return _safe_error_page()
