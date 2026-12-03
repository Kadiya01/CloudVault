# CloudVault

CloudVault is a cloud-based file storage and backup system built with Python,
Flask, SQLite, HTML/Jinja2, plain CSS and minimal vanilla JavaScript.

This repository contains the completed **Stage 1-9** implementation:

- Stage 1: Project setup, database schema and storage directories.
- Stage 1.1: Cross-user database integrity and transaction-safe initialisation.
- Stage 2: Registration, login/logout, password hashing, session security and
  role-based access control.
- Stage 3: File and folder management, upload/download, quota enforcement,
  tags, filename/tag search and soft deletion to the recycle bin.
- Stage 4: Resumable 2 MB chunked uploads with progress, resume, retry and
  expired-session cleanup.
- Stage 5: Versioned SHA-256 backups, version restore and damaged-copy
  detection.
- Stage 6: Recycle-bin restore/permanent deletion and expiring secret share
  links.
- Stage 7: Administrator account creation, status/role/quota management and
  transactional audit logging.
- Stage 8: Intensive security, concurrency, integrity and failure-injection
  testing with defect fixes.
- Stage 9: Serialised quota enforcement, download checksum verification,
  JSON API error handling, administrator account deletion and complete
  upload/download/deletion/share-access auditing.

Supporting Stage 9 documentation is in `docs/`:

- `docs/API.md` - endpoints, authentication, CSRF and error contracts.
- `docs/DEPLOYMENT.md` - setup, configuration and Linux verification status.
- `docs/ACCOUNT_DELETION.md` - deletion semantics, quarantine and limitations.
- `docs/BACKUP_RETENTION.md` - version, recycle-bin and backup retention rules.
- `docs/AUDIT.md` - audit actions, guarantees and retention guidance.

## Requirements

- Python 3.14 (developed against Python 3.14.10)
- The project virtual environment at `venv/`

## Setup

```powershell
# Activate the existing environment (Windows PowerShell)
.\venv\Scripts\Activate.ps1

# Install the declared dependencies
pip install -r requirements.txt

# Provide a secret key (required; there is no insecure fallback)
$env:CLOUDVAULT_SECRET_KEY = "replace-with-a-long-random-value"

# Initialise the database schema (creates instance/cloudvault.db)
flask --app app init-db

# Run the development server
python app.py
```

On Linux/macOS, activate the environment with `source venv/bin/activate` and set
the secret with `export CLOUDVAULT_SECRET_KEY="..."`.

Generate a strong secret, for example:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### Session cookie settings

- `SESSION_COOKIE_HTTPONLY = True`
- `SESSION_COOKIE_SAMESITE = "Lax"`
- `SESSION_COOKIE_SECURE` is **off by default** for local HTTP development.
  Enable it for HTTPS/production with `CLOUDVAULT_COOKIE_SECURE=1`.

The application refuses to start if `CLOUDVAULT_SECRET_KEY` is missing.

## Administrator provisioning

Public registration always creates a normal `user` account. Administrators are
created only through the trusted CLI command:

```powershell
flask --app app create-admin
```

The command prompts for username, email and password (password input is hidden
and confirmed). The password is hashed before storage and is never printed.
Username and email uniqueness are enforced.

## Administration account management (Stage 7)

Signed-in administrators can create and manage accounts through the admin API.
All endpoints require an administrator session; mutations also require the CSRF
token. Responses are JSON and never include password hashes or session data.

| Endpoint | Purpose |
|---|---|
| `GET /api/admin/overview` | Read-only system metrics |
| `GET /api/admin/users` | Paginated, searchable and filterable user directory |
| `GET /api/admin/users/<id>` | Single user details |
| `POST /api/admin/users` | Create a standard user |
| `PATCH /api/admin/users/<id>` | Update account status, role or quota |
| `DELETE /api/admin/users/<id>` | Permanently delete a user and owned content |

`PATCH` accepts any combination of `is_active` (boolean or `0`/`1`), `role`
(`user` or `admin`) and `quota_bytes` (non-negative integer; `0` keeps the
configured default quota). Empty requests, unknown fields and invalid values are
rejected.

Account enable/disable changes `users.is_active`. Disabling blocks sign-in and
clears the account's existing session on its next request; public share links are
unchanged by disabling an account. Role changes take effect on the target user's
next request. Quota changes never delete existing files: reducing a quota below
current usage only prevents further uploads until usage falls under the limit.

Administrator protections are enforced server-side inside a
`BEGIN IMMEDIATE` transaction: administrators cannot disable their own account or
remove their own administrator role, and the last active administrator cannot be
disabled or demoted (including concurrent attempts).

Every successful change writes an `activity_logs` row in the same transaction
with the acting administrator, target user, action, before/after values and IP
address. Actions are `admin_user_created`, `admin_user_enabled`,
`admin_user_disabled`, `admin_user_role_changed` and
`admin_user_quota_changed`. If the audit insert fails, the account change is
rolled back.

### Permanent account deletion (FR9)

`DELETE /api/admin/users/<id>` permanently removes a non-self account and all
of its owned database rows: files, versions, shares, folders, tags, upload
sessions and related activity links. The acting administrator is revalidated
inside a `BEGIN IMMEDIATE` transaction so concurrent deletions cannot remove
every active administrator. Self-deletion and removal of the last active
administrator return `409`.

Owned physical directories (`storage/<id>`, `backup/<id>` and temporary upload
session directories) are atomically renamed into quarantine before the database
delete, restored if the transaction fails, and purged after commit. The response
reports `cleanup_complete` and `cleanup_failures`; a failed purge leaves data
consistent but requires operator cleanup. Each deletion writes an
`admin_user_deleted` audit row containing counts only (no paths or secrets).
See `docs/ACCOUNT_DELETION.md`.

## Routes

| Route | Method | Access |
|---|---|---|
| `/` | GET | Redirects to dashboard or login |
| `/register` | GET, POST | Public (logged-out users) |
| `/login` | GET, POST | Public (logged-out users) |
| `/logout` | POST | Any authenticated user |
| `/dashboard` | GET | Authenticated users |
| `/admin` | GET | Administrators only |
| `/admin/users` | GET | Administrators only |
| `/admin/users/<id>` | GET | Administrators only |
| `/api/admin/overview` | GET | Administrators only (JSON) |
| `/api/admin/users` | GET, POST | Administrators only (JSON; CSRF header for POST) |
| `/api/admin/users/<id>` | GET, PATCH, DELETE | Administrators only (JSON; CSRF header for PATCH/DELETE) |
| `/files` | GET | Authenticated users |
| `/folders/<id>` | GET | Authenticated owner |
| `/folders` | POST | Authenticated users |
| `/folders/<id>/rename` | POST | Authenticated owner |
| `/folders/<id>/move` | POST | Authenticated owner |
| `/files/upload` | POST | Authenticated users |
| `/files/<id>` | GET | Authenticated owner |
| `/files/<id>/download` | GET | Authenticated owner |
| `/files/<id>/rename` | POST | Authenticated owner |
| `/files/<id>/move` | POST | Authenticated owner |
| `/files/<id>/delete` | POST | Authenticated owner (soft delete) |
| `/tags` | POST | Authenticated users |
| `/files/<id>/tags` | POST | Authenticated owner |
| `/files/<id>/tags/<tag_id>/delete` | POST | Authenticated owner |
| `/api/files/<id>/versions` | GET | Authenticated owner (JSON) |
| `/api/files/<id>/versions/<version_id>/restore` | POST | Authenticated owner (JSON + CSRF header) |
| `/recycle-bin` | GET | Authenticated users |
| `/api/recycle-bin` | GET | Authenticated users (JSON) |
| `/api/recycle-bin/files/<id>/restore` | POST | Authenticated owner (JSON + CSRF header) |
| `/api/recycle-bin/files/<id>/delete` | POST | Authenticated owner (JSON + CSRF header) |
| `/api/recycle-bin/purge` | POST | Authenticated users (JSON + CSRF header) |
| `/shares` | GET | Authenticated users |
| `/api/files/active` | GET | Authenticated users (JSON) |
| `/api/shares` | GET, POST | Authenticated users (JSON; CSRF header for POST) |
| `/api/shares/<id>/revoke` | POST | Authenticated owner (JSON + CSRF header) |
| `/api/s/<token>` | GET | Public share metadata (JSON) |
| `/s/<token>` | GET | Public share page |
| `/s/<token>/download` | GET | Public share download |
| `/api/uploads/start` | POST | Authenticated users (JSON + CSRF header) |
| `/api/uploads/<session_id>/status` | GET | Authenticated session owner |
| `/api/uploads/<session_id>/chunk/<n>` | PUT | Authenticated session owner (raw bytes + CSRF header) |
| `/api/uploads/<session_id>/complete` | POST | Authenticated session owner (CSRF header) |

## Resumable uploads

The My Files upload form uses the resumable API when JavaScript is available and
falls back to the normal `/files/upload` form otherwise.

- Chunk size is fixed at **2 MB**; the server calculates the exact final chunk.
- A session expires **24 hours** after creation. Expiry is derived from
  `upload_sessions.created_at`; no schema column was added.
- Chunks live under `temporary_uploads/<upload_id>/` and are never exposed
  directly. Upload IDs are random 32-character hex values.
- The browser can query `/api/uploads/<id>/status` to receive received/missing
  chunk numbers and resume after an interruption.
- The frontend stores the active session in `localStorage`. After a reload,
  select the same file and click **Resume upload** (the browser must provide the
  file data again); the server already holds completed chunks.
- `POST /api/uploads/<id>/complete` revalidates extension, size and quota,
  assembles chunks in order, hashes the result with SHA-256 in 64 KB reads and
  atomically moves the file into `storage/<user_id>/`.
- Repeated chunk requests overwrite the chunk atomically and are safe.
- Completed uploads are recorded as normal `files` rows; the session is marked
  `completed` and temporary chunks are removed.

CSRF tokens are sent in the `X-CSRF-Token` header for JSON and raw chunk
requests, while ordinary HTML forms continue to use the hidden field.

### Expired upload cleanup

Run the idempotent CLI command to remove expired temporary chunks, mark stale
in-progress sessions `aborted`, and leave permanent files untouched:

```powershell
flask --app app cleanup-uploads
```

Only sessions older than the 24-hour TTL are touched. The command can be run
with no active uploads and repeatedly without side effects.

## Security measures

- Passwords are hashed with Werkzeug's password-hashing utilities (current
  default: scrypt). Plaintext passwords are never stored or logged.
- All state-changing requests require a synchroniser CSRF token stored in the
  signed session; invalid or missing tokens return HTTP 400. HTML forms submit
  it as a hidden field; upload API calls send `X-CSRF-Token`.
- Authentication and role checks run on the server. `login_required` and
  `admin_required` decorators protect routes.
- Public registration ignores any submitted role; accounts are always `user`.
- Login uses username or email, verifies the hash and rejects inactive accounts.
- Login attempts (success and failure) are recorded in `login_attempts`; the
  password is never recorded.
- Login messages are generic to avoid revealing whether an account exists.
- The session is cleared before a new login and on logout.
- Templates never receive password hashes.
- File routes check ownership on the server; another user's file or folder
  returns 404 rather than revealing its existence.
- Uploaded files are stored under `storage/<user_id>/` using random UUID names;
  the original name is kept only as display metadata and is sanitised.
- Allowed upload extensions are checked on the server and configured through
  `CLOUDVAULT_ALLOWED_EXTENSIONS`; `MAX_CONTENT_LENGTH` limits request size.
- SHA-256 checksums are computed while streaming uploads in 64 KB chunks.
- Uploads are written to `temporary_uploads/` first and atomically moved into
  place, so an interrupted write never appears as a complete file.
- Normal and resumable uploads serialise the final quota check and write inside
  `BEGIN IMMEDIATE`; usage is recalculated from the `files` table so two
  concurrent uploads cannot both exceed the quota.
- Downloads re-verify the stored bytes against the accepted SHA-256 checksum
  and size before serving content, for both private files and public shares.
  Missing, malformed or mismatched checksum metadata blocks the download.
- Unexpected database errors on `/api/` routes return generic JSON `500`
  responses after rolling back the request connection; HTML routes keep their
  rendered error page. Internal SQL, filesystem paths and tracebacks are never
  returned to clients.
- Uploads, downloads, soft deletions and public share opens/downloads write
  `activity_logs` rows. Mutation audits commit atomically with the mutation;
  read/download audits are best-effort and never block the response.
- Upload-session routes require authentication and match `user_id` as well as
  the random upload ID, so another user's session returns 404.
- Chunk numbers, indexes and sizes are validated on the server; temporary paths
  are built from validated IDs and rejected if they escape
  `temporary_uploads/`.
- Chunks are written to unique temporary files and atomically renamed only after
  the expected byte count has been written. Finalization checks every chunk,
  rechecks extension/size/quota and removes the new permanent file if the
  database transaction fails.
- No JSON response or API error contains a server filesystem path.

## Quota configuration

New accounts receive `DEFAULT_USER_QUOTA_BYTES` (100 MiB by default), which can
be changed with `CLOUDVAULT_DEFAULT_QUOTA_BYTES`. Existing accounts with a stored
quota of `0` fall back to this default in the current UI and upload check.

## Project layout

```text
CloudVault/
|-- app.py                 Development entry point
|-- config.py              Environment-driven configuration
|-- requirements.txt       Flask + pytest
|-- schema.sql             Approved 11-table SQLite schema
|-- app/
|   |-- __init__.py        Flask factory, CLI commands, app hooks
|   |-- auth.py            Registration, login, roles, helpers
|   |-- csrf.py            Minimal CSRF protection
|   |-- database.py        Connections, initialisation, verification
|   |-- files.py           File, folder, tag, quota and download logic
|   |-- uploads.py         Resumable upload API and expired-session cleanup
|   |-- versions.py        Version history/restore API
|   |-- versioning.py      Initial backup creation and 5-version retention
|   |-- shares.py          Share links, public page/download and access audits
|   |-- recycle_bin.py     Soft-delete restore, permanent delete and purge
|   |-- admin.py           Admin APIs/pages and permanent account deletion
|   |-- audit.py           Atomic and best-effort activity logging
|   |-- integrity.py       SHA-256 download verification
|   `-- errors.py          API-aware JSON/HTML error handlers
|-- docs/                  API, deployment, deletion, retention and audit docs
|-- instance/              SQLite database (runtime, ignored)
|-- storage/               Current files (runtime, ignored)
|-- backup/                Versioned backup copies (runtime, ignored)
|-- temporary_uploads/     Incomplete uploads and chunks (runtime, ignored)
|-- static/css/app.css     Plain CSS
|-- static/js/app.js       Minimal vanilla JavaScript (password, view, Data Saver)
|-- static/js/uploads.js   Chunked upload, progress, resume and retry UI
|-- static/js/admin.js     Admin API actions and confirm modal
|-- templates/             Jinja2 templates (auth, files, admin, shares, errors)
|-- tests/                 Stage 1-9 automated tests
|-- PROJECT_DEVELOPMENT_PROTOCOL.md
`-- REQUIREMENTS_TRACEABILITY_MATRIX.md
```

## Database

The database lives at `instance/cloudvault.db`. The approved schema contains
exactly these 11 application tables:

`users`, `folders`, `files`, `file_versions`, `tags`, `file_tags`, `shares`,
`upload_sessions`, `backup_checks`, `activity_logs`, `login_attempts`.

### Schema decisions and assumptions

- **Timestamps** are stored as ISO-8601 UTC text using
  `strftime('%Y-%m-%dT%H:%M:%fZ', 'now')`.
- **Foreign keys** are enabled on every connection (`PRAGMA foreign_keys = ON`).
- **Cross-user ownership** is enforced with composite foreign keys, so a record
  cannot reference another user's folder, file or tag.
- **Passwords** are stored only as `password_hash`.
- **Folders** support self-referencing parent/child relationships with partial
  unique indexes for name uniqueness.
- **Files** use `status` (`active`/`deleted`) plus `deleted_at` for the recycle
  bin.
- **Versions** are unique per `(file_id, version_number)` with SHA-256 checksums.
- **`users.used_bytes`** is a cached aggregate for quota checks; later stages
  must maintain it transactionally.
- **`upload_sessions`** tracks chunk progress for resumable uploads; incomplete
  uploads never appear as files until `complete` succeeds. Chunk size is the
  fixed 2 MB protocol constant and expiry is derived as `created_at + 24 hours`,
  so the approved schema was not altered.
- **`activity_logs`** and **`login_attempts`** are append-only audit records.

### Idempotent, transaction-safe initialisation

`init_db()` applies `schema.sql` atomically. It uses `IF NOT EXISTS` statements,
so repeated runs are safe. A schema error rolls back and leaves the database
unchanged. No seed users or sample business data are inserted.

## Storage warning

`backup/` is on the same server as primary storage. This protects against
accidental file loss but **not** against total server or disk failure. Off-site
backup is out of scope for this project.

## Tests

```powershell
python -m pytest -q
```

Tests use isolated temporary databases, storage, backup and temporary-upload
directories with explicit test secrets; the development database and project
storage are never used.

Current result: **215 passed, 1 skipped** on Windows 10 Pro `10.0.19045` /
Python 3.14.10 (2026-12-02). This records the environment actually tested; it is
not a minimum Windows version requirement. The suite covers Stage 1/1.1
database constraints, Stage 2 authentication/access control/CSRF, Stage 3
files/folders/tags/quota, Stage 4
resumable uploads, Stage 5 versions/backup verification, Stage 6 recycle bin
and shares, Stage 7 administration, Stage 8 security/regression scenarios, and
Stage 9 quota serialisation, download integrity, JSON error handling, complete
audit events and administrator account deletion. The skipped test requires
creating a symbolic link, which some Windows configurations do not permit.
Linux execution remains pending. NFR2 physical-device verification and NFR5
Linux verification were deferred by the owner on 2026-12-02 and remain
**BLOCKED / NOT VERIFIED**; they are not waived. See `docs/DEPLOYMENT.md` and
`STAGE9_5_OWNER_DECISION.md`.
