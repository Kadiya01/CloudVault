# Phase 4 Linux portability inspection

Date: 2026-12-01

This is a static inspection only. It is not a Linux execution result and cannot
close NFR5.

## Files inspected

- `README.md`
- `docs/DEPLOYMENT.md`
- `requirements.txt`
- `config.py`
- `app.py`
- `app/__init__.py`
- `app/database.py`
- `app/files.py`
- `app/uploads.py`
- `app/versions.py`
- `app/versioning.py`
- `app/admin.py`
- `app/recycle_bin.py`
- `app/auth.py`
- `tests/test_stage8_shares.py`

## Observations

- Deployment documentation contains both Windows/PowerShell and Linux/macOS
  setup commands, including `python3 -m venv`, `source venv/bin/activate`,
  `pip install -r requirements.txt`, `flask --app app init-db`,
  `create-admin`, `python app.py`, `pytest`, and `compileall`.
- `docs/DEPLOYMENT.md` already states that Linux execution is pending and that
  `python app.py` is a development entry point; production requires an external
  WSGI server, HTTPS reverse proxy, and `CLOUDVAULT_COOKIE_SECURE=1`.
- `requirements.txt` declares only `Flask>=3.1,<4` and `pytest>=8.3,<9`.
- Path handling uses `pathlib.Path` and `Path.resolve()` for database, storage,
  backup, temporary-upload, and traversal checks. No hardcoded drive letters or
  Windows path separators were found in application code.
- Database creation uses `pathlib`, `sqlite3`, and `BEGIN IMMEDIATE`; these are
  supported by SQLite on Linux, but Linux locking behavior was not executed.
- Atomic publication and restore code uses `os.replace`, `unlink`, and
  `shutil`; these APIs are cross-platform, but Linux filesystem behavior was not
  executed.
- Runtime configuration is environment-driven: secret key, cookie security,
  upload size, allowed extensions, and default quota. No Linux-specific secret
  or path fallback is required.
- CLI commands use Click and have no Windows-only shell dependency.
- The standard test suite uses temporary directories and a test secret; it does
  not require the development database or storage.
- One share test creates a symbolic link when supported and otherwise skips.
  On Linux it may execute rather than skip; its Linux result is unknown.
- The repository documentation and prior test report say Windows 11, while this
  host reports Windows 10 Pro 10.0.19045. This is a documentation/host
  discrepancy, not Linux verification.

## Portability risks requiring real Linux execution

- Python 3.14 availability and dependency installation on Linux.
- Case-sensitive filesystem behavior for imports, templates, and static files.
- Linux file ownership/permissions for `instance/`, `storage/`, `backup/`, and
  `temporary_uploads/`.
- SQLite `BEGIN IMMEDIATE` and crash/rollback behavior on a Linux filesystem.
- Atomic `os.replace` behavior across the configured storage locations.
- Symbolic-link handling and permission-denied behavior on Linux.
- Development-server startup, HTML/API routes, uploads, downloads, resumable
  uploads, versions/restores, deletion, sharing, admin actions, and audit
  logging under Linux.

## Conclusion

Static inspection found no obvious Linux-only blocker, but no genuine Linux
environment was available. NFR5 remains **BLOCKED / NOT VERIFIED**. No
application code, schema, dependencies, or documentation were changed by this
inspection.
