# Requirements Traceability Matrix — Initial Baseline

This matrix is based on the academic report and the approved project decisions recorded in `PROJECT_DEVELOPMENT_PROTOCOL.md`. It must be updated whenever implementation and testing provide actual evidence.

**Stage 1 update (2026-11-22):** Setup and Database Schema is complete. The Flask application skeleton and the 11-table SQLite schema exist and were verified by executed tests.

**Stage 1.1 corrective update (2026-11-22):** Database integrity was strengthened with composite foreign keys that prevent cross-user relationships, schema initialisation was made transaction-safe, and ownership-integrity plus rollback tests were added.

**Stage 2 update (2026-11-22):** Registration, login, logout, password hashing, session security, CSRF protection and role-based access control were implemented and verified with automated tests. FR1 and NFR1 are now **Verified**. Later-stage functional requirements remain **Not started**; NFR2 and NFR5 remain **In progress**.

**Stage 3 update (2026-11-23):** File and folder management, upload/download, quota enforcement, tags, search and soft deletion were implemented. FR2, FR3, FR8 and FR13 move to **Implemented, unverified** because the stage instructions defer automated testing. No schema changes were made. Resumable uploads, versioned backups, recycle-bin restore and sharing remain **Not started**.

**Stage 4 update (2026-11-23):** Resumable 2 MB chunked uploads, session status/resume, progress UI, retry and expired-session cleanup were implemented using the existing `upload_sessions` table. FR12 moves to **Implemented, unverified**; NFR3 and NFR4 also move to **Implemented, unverified**. No schema changes were made. Versioned backups, recycle-bin restore and sharing remain **Not started**.

**Stage 7 update (2026-11-28):** Administrator account creation plus account enable/disable, role changes and quota changes were implemented through JSON APIs with server-side protections and transactional audit logging. FR9 moves to **In progress** (user deletion is intentionally out of scope); FR10 moves to **In progress** (account lifecycle auditing only). Focused tests in `tests/test_admin_accounts.py` cover validation, authorization, CSRF, protections, audit atomicity, quota retention and session invalidation. No schema changes were made.

**Stage 8 update (2026-11-28):** Intensive testing added 85 scenarios across authentication, authorization, administration, audit/concurrency, files, folders, tags, quota, resumable uploads, versions/backups, recycle bin, shares, malformed input and failure injection. This is the first executed automated-test evidence for the Stage 3–6 features, so FR2–FR8 and FR11–FR13 move to **Verified**; FR9 and FR10 remain **In progress** because user deletion and full upload/download/share-access event logging are still out of scope. One security-logging defect was found and fixed: unrecognised client user-agents were stored as `NULL` because `UserAgent` is falsy when it cannot classify the string; `app/auth.py` now reads `.string` directly. Test fixtures were also corrected to isolate storage, backup and temporary-upload directories. No schema changes were made.

## Status Values

- Not started
- In progress
- Implemented, unverified
- Verified
- Blocked

## Functional Requirements

| ID | Requirement Description | Source | Development Stage | Planned Implementation Component | Verification Method | Current Implementation Status | Test Evidence | Outstanding Issues |
|---|---|---|---|---|---|---|---|---|
| FR1 | A user can register, log in and log out. | Academic report | 2 | `users`, `login_attempts` tables; auth routes; Flask session | Manual + automated auth tests | Verified | `tests/test_auth.py` registration, login (username/email), logout, inactive account, generic errors and login-attempt recording; 66-test suite passed 2026-11-22. Manual smoke: register 302→/login, login 302→/dashboard, logout 302→/login. | No rate limiting/account lockout beyond attempt logging; no password reset or email verification (out of scope for this stage). |
| FR2 | A user can upload files and download their own files. | Academic report | 3 | `files` table; `storage/`; upload/download routes | Functional upload/download tests with ownership checks | Verified | `tests/test_stage8_files.py`: upload/download byte equality, SHA-256, allowed extensions, traversal names, foreign-folder rejection, missing objects, quota and body-size limits. Stage 8 full suite: 187 passed, 1 skipped. | No download activity logging yet (FR10); downloads are not re-hashed on read. |
| FR3 | A user can create folders, rename and move files. | Academic report | 3 | `folders` table; file/folder routes | Folder and file operation tests | Verified | `tests/test_stage8_files.py`: folder create/rename/move, duplicate-name handling, cycle prevention, direct-child listing, file rename/move and cross-user rejection. | Folder deletion is not implemented (not in approved scope); no remaining functional gap for create/rename/move. |
| FR4 | The system creates a new backup version on every upload or replacement. | Academic report | 5 | `file_versions` table; `backup/` | Version-creation tests on upload and replace | Verified | `tests/test_stage8_files.py` and `tests/test_stage8_backups_admin.py`: each completed upload creates a verified initial `file_versions` row; restoring a version first snapshots the current bytes as a new version, so replacement preserves history; retention caps at five versions. | No separate in-place replace/edit endpoint exists; replacement occurs through version restore and versioned backup creation is covered on upload. |
| FR5 | A user can view version history and restore any version. | Academic report | 5 | `file_versions` table; history and restore routes | Version history and restore tests | Verified | `tests/test_stage8_files.py` and `tests/test_stage8_backups_admin.py`: owner-scoped listing, restore byte equality, checksum verification, damaged/missing backup rejection without modifying the live file, retention and used-bytes recalculation. | None recorded. |
| FR6 | Deleted files go to a recycle bin and can be restored within 30 days. | Academic report | 6 | `files` status fields; recycle bin routes | Recycle bin and 30-day expiry tests | Verified | `tests/test_stage8_recycle_bin.py`: soft delete, owner scoping, restore, 30-day expiry, missing/unsafe physical objects, permanent delete, purge, audit rows and quarantine rollback. | No folder-level recycle-bin deletion; file-level requirement is covered. |
| FR7 | A user can share a file by a secret link with an expiry date. | Academic report | 6 | `shares` table; share routes | Share link generation and expiry tests | Verified | `tests/test_stage8_shares.py`: token generation, validation, expiry, revocation, owner scoping, minimal public metadata, public page/download, disabled-owner behaviour unchanged, unsafe paths and XSS escaping. | None recorded. |
| FR8 | The system enforces a per-user storage quota. | Academic report | 3 | `users` quota field; upload validation | Quota enforcement tests | Verified | `tests/test_stage8_files.py` and `tests/test_stage8_uploads.py`: normal and resumable uploads reject over-quota requests, quota is rechecked inside finalization, `used_bytes` is recalculated after upload/delete, `quota_bytes = 0` uses the configured default and admin quota updates preserve existing data. | Normal-upload quota is still checked before the final write, so a true concurrent race remains possible (D4); SQLite writes serialise finalization but do not make the pre-check atomic. |
| FR9 | An administrator can add, disable or delete users and change quotas. | Academic report | 7 | `users` table; admin API routes; role checks; `BEGIN IMMEDIATE` protections | Admin operation and role-check tests | In progress | `tests/test_admin_accounts.py`: 37 focused tests passed (create, enable/disable, role, quota, validation, auth, CSRF, self/last-admin protections, rollback) | User deletion is not implemented; it was not part of the approved Stage 7 backend scope because it requires content/storage cleanup |
| FR10 | The system logs uploads, downloads, deletions and logins. | Academic report | 7 | `activity_logs`, `login_attempts` tables | Activity logging tests | In progress | Account creation/status/role/quota changes write transactional `activity_logs` rows; rollback-on-audit-failure test passes | Upload/download/deletion/login event logging is not implemented by this stage |
| FR11 | An administrator can verify backups using checksums and identify damaged copies. | Academic report | 5 and 7 | `backup_checks` table; checksum verification | Backup verification and corruption detection tests | Verified | `tests/test_stage8_files.py` and `tests/test_stage8_backups_admin.py`: restore verifies SHA-256 and size, records `backup_checks` rows for ok/damaged/missing outcomes, rejects damaged or missing backups without changing the live file, and detects corrupted backup content. | Verification is user-triggered through restore; no separate bulk admin scan endpoint. |
| FR12 | Large files are uploaded in chunks and interrupted uploads can be resumed. | Academic report | 4 | `upload_sessions` table; `temporary_uploads/` | Chunked and resume upload tests | Verified | `tests/test_stage8_uploads.py`: start/status/chunk/complete, duplicate chunks, missing chunks, ownership, quota recheck, expiry, cleanup and backup-failure rollback; fixed 2 MB chunks and 24-hour derived expiry. | After a full page reload the browser must reselect the same file; concurrent completion is guarded only by the session status update. |
| FR13 | A user can add tags and search by filename or tag. | Academic report | 3 | `tags`, `file_tags` tables; search routes | Tagging and search tests | Verified | `tests/test_stage8_files.py`: tag creation/assignment/removal, duplicate handling, tag filtering, filename search with wildcard escaping and ownership isolation. | Tag names are case-sensitive per the approved schema; no global tag-management UI. |

## Non-Functional Requirements

| ID | Requirement Description | Source | Development Stage | Planned Implementation Component | Verification Method | Current Implementation Status | Test Evidence | Outstanding Issues |
|---|---|---|---|---|---|---|---|---|
| NFR1 | Security: hashed passwords and access control. | Academic report | 2 | Auth module; role checks; Flask session and CSRF protection | Security review and access-control tests | Verified | Werkzeug password hashing verified in tests; server-side `login_required`/`admin_required`; CSRF rejects missing/invalid tokens (400); HttpOnly + SameSite cookies; secret required from environment; unauth/normal/admin access tests passed 2026-11-22. | Secure cookie requires `CLOUDVAULT_COOKIE_SECURE=1` in HTTPS; no rate limiting, MFA or password reset yet. |
| NFR2 | Usability: a simple interface that works on phones. | Academic report | 3 | Jinja2 templates; plain CSS; `static/css/app.css` | Responsive/manual visual checks | In progress | Responsive auth, dashboard, admin, 403, My Files and file-detail templates implemented; My Files adds breadcrumbs, quota bar, compact view, Data Saver and a resumable-upload panel with progress/status/resume/retry; small-screen table becomes label/value rows. | Real-device/mobile visual verification not yet performed; later-stage UI pending. |
| NFR3 | Reliability: no file loss on failed uploads. | Academic report | 4 | `temporary_uploads/`; `upload_sessions` table | Interrupted upload recovery tests | Verified | `tests/test_stage8_uploads.py`: chunks use unique temporary files, assembly verifies every chunk and checksum, finalization failure rolls back the database and removes the new permanent file, chunks remain retryable, and cleanup never touches permanent storage. | No true concurrent-failure stress test; transient orphaned temp files are handled by the idempotent cleanup command. |
| NFR4 | Performance: upload progress for large files. | Academic report | 4 | `static/js/uploads.js`; chunked upload flow | Progress reporting tests | Implemented, unverified | `static/js/uploads.js` shows percentage, progress bar, per-chunk status, automatic retry, explicit resume/retry and success/error messages; server status reports received/missing chunks. | Progress behaviour not verified in a real browser; no timing/throughput benchmark. |
| NFR5 | Portability: runs on Windows and Linux. | Academic report | 1 | Flask app; `pathlib`-based paths; schema initialisation | Cross-platform run verification | In progress | Full suite (66 tests) executed and passed on Windows 11 / Python 3.14.10, 2026-11-22. Linux not yet executed. | Linux run has not been verified. |

## Stage 1 Verification Evidence

| Check | Actual Result |
|---|---|
| Schema initialisation | `flask --app app init-db` reported all 11 application tables verified |
| Database path | `instance/cloudvault.db` |
| Application tables found | 11 |
| Table names | `activity_logs`, `backup_checks`, `file_tags`, `file_versions`, `files`, `folders`, `login_attempts`, `shares`, `tags`, `upload_sessions`, `users` |
| Legacy tables (`versions`, `activity_log`) | Absent |
| Foreign-key enforcement | Enabled (`PRAGMA foreign_keys = 1`) |
| Automated tests (initial Stage 1 run) | `python -m pytest -q` → 30 passed, 0 failed, 0 skipped |
| Test database isolation | Tests use temporary databases; development database untouched |

## Stage 1.1 Corrective Verification Evidence

| Check | Actual Result |
|---|---|
| Existing database before migration | 11 tables, **0 records** across all tables |
| Backup taken before schema change | `C:\Users\JAKADIYA\AppData\Local\Temp\opencode\cloudvault-db-backup-20261122-233308.db` |
| Migration approach | Atomic drop-and-recreate of empty tables inside one `BEGIN IMMEDIATE … COMMIT` transaction; aborted automatically if any rows existed |
| Application tables after migration | 11 |
| Legacy tables (`versions`, `activity_log`) | Absent |
| Foreign-key enforcement | Enabled (`PRAGMA foreign_keys = 1`) |
| Folder parent ownership | Composite FK `(parent_id, user_id) → folders(id, user_id)` |
| File folder ownership | Composite FK `(folder_id, user_id) → folders(id, user_id)` |
| File–tag ownership | `file_tags.user_id` with composite FKs to `files(id, user_id)` and `tags(id, user_id)` |
| Share ownership | Composite FK `(file_id, user_id) → files(id, user_id)` |
| Upload-session ownership | Composite FKs to `files(id, user_id)` and `folders(id, user_id)` |
| Transaction safety | `executescript` wrapped in explicit `BEGIN IMMEDIATE … COMMIT`; failure rolls back and leaves no partial schema |
| Automated tests (Stage 1.1) | `python -m pytest -q` → 43 passed, 0 failed, 0 skipped |
| Re-running initialisation | `flask --app app init-db` re-ran successfully; all 11 tables verified; existing data preserved (0 records) |

## Stage 2 Verification Evidence

| Check | Actual Result |
|---|---|
| Registration | Implemented; successful registration redirects to `/login`; role forced to `user`; duplicate username/email and invalid input rejected |
| Password storage | Werkzeug hash verified; plaintext password absent from stored hash and response body |
| Login | Username and email identifiers accepted; correct password creates session; wrong password, unknown account and inactive account rejected with a generic message |
| Logout | POST `/logout` clears the session; protected page redirects to login afterwards |
| Login attempts | `login_attempts` records successes and failures with `user_id` where known; no password stored |
| Session security | `SECRET_KEY` required from `CLOUDVAULT_SECRET_KEY`; missing key raises `RuntimeError`; HttpOnly and SameSite=Lax cookies; Secure configurable |
| CSRF | Missing or invalid token on login/register submissions returns HTTP 400 |
| Role protection | `/dashboard` redirects unauthenticated users; `/admin` returns 403 for normal users and 200 for administrators |
| Role elevation | Public registration with submitted `role=admin` still creates a `user` |
| Administrator provisioning | `flask --app app create-admin` created an admin with hashed password; duplicate rejected; password not printed |
| Application startup | `flask --app app routes` listed all expected routes with `CLOUDVAULT_SECRET_KEY` set |
| Manual smoke test | register 302→`/login`, login 302→`/dashboard`, dashboard 200, admin-as-user 403, logout 302→`/login`, post-login redirect to `/login`, login without CSRF 400 |
| Automated tests | `python -m pytest -q` → **66 passed**, 0 failed, 0 skipped |
| Development database | Unchanged: 11 tables, 0 users, 0 login attempts |

## Stage 3 Verification Evidence

| Check | Actual Result |
|---|---|
| Scope | File/folder create, rename, move, upload, download, tags, filename/tag search and soft deletion implemented; Stage 4–6 features excluded |
| Schema | No changes to `schema.sql`; all 11 approved tables unchanged |
| Ownership | Every file, folder and tag operation resolves records by `id` + `user_id`; missing or foreign records return 404 |
| Upload validation | Server-side extension allow-list and `MAX_CONTENT_LENGTH`; empty files rejected |
| Upload storage | Random UUID filename under `storage/<user_id>/`; original display name sanitised with `secure_filename` |
| Integrity | SHA-256 computed while streaming in 64 KB chunks and stored in `files.checksum_sha256` |
| Failure handling | Data written to `temporary_uploads/` first, atomically moved with `os.replace`; database rollback removes the new physical file |
| Quota | Upload rejected before acceptance when `used_bytes + size` exceeds quota; `used_bytes` recalculated from `files` after upload and soft delete |
| Folder safety | Moving a folder into itself or a descendant is rejected; same-user parent and target folders are required |
| Search safety | User input escaped for SQL `LIKE`; tag filter is constrained by `user_id` |
| Soft deletion | Delete sets `status='deleted'` and `deleted_at`; physical file retained for the Stage 6 recycle bin |
| UI | `/files` and `/folders/<id>` list folders/files, show breadcrumbs/quota, offer upload/new-folder/tag forms, search, compact view and Data Saver; file detail shows checksum and tags |
| Static checks | `python -m compileall` succeeded; all templates parsed; blueprint registered 14 file/folder/tag routes |
| Automated tests | **Not run** — Stage 3 instructions defer the test suite; no pass result is claimed |
| Development database | No Stage 3 migration or schema write was performed; development data was not modified by verification |

## Stage 4 Verification Evidence

| Check | Actual Result |
|---|---|
| Scope | Resumable chunked uploads only; Stage 5–6 features not added |
| Chunk size | Fixed at 2 MB (`2 * 1024 * 1024` bytes); final chunk size calculated by the server |
| Session expiry | Derived as `created_at + 24 hours`; no schema column added |
| Schema | No changes to `schema.sql`; `upload_sessions` reused with its existing columns/statuses |
| Endpoints | `POST /api/uploads/start`, `GET /api/uploads/<id>/status`, `PUT /api/uploads/<id>/chunk/<n>`, `POST /api/uploads/<id>/complete` |
| Authentication | Every API endpoint rejects unauthenticated callers with JSON 401; session lookups match both random upload ID and `user_id` |
| Ownership | Another user's session returns 404; status/chunk/complete do not reveal paths or foreign session details |
| CSRF | Header `X-CSRF-Token` accepted for JSON/raw requests; existing form-field flow preserved; missing token returns 400 |
| Start validation | Filename sanitised and extension checked; positive integer size; `MAX_CONTENT_LENGTH`; owner-scoped destination folder; quota pre-check |
| Chunk validation | Session active/not expired; index in range; exact expected byte count from HTTP Content-Length and streamed count; unique temp file then atomic rename |
| Repeated chunks | Overwrites the same chunk atomically; isolated smoke verified a repeated chunk does not duplicate progress |
| Assembly | Every chunk present and exact size; ordered assembly; SHA-256 with 64 KB reads; total size rechecked |
| Finalization | Extension/size/quota rechecked; UUID permanent name; atomic move into `storage/<user_id>/`; files row and completed session committed together |
| Failure handling | Database rollback and removal of the new permanent file on finalization failure; chunks remain available for retry |
| Quota | Rechecked inside the finalization transaction after the session write lock; `used_bytes` recalculated from `files`; session data is not counted twice |
| Cleanup | `flask --app app cleanup-uploads` removes expired temp directories, marks stale in-progress sessions `aborted`, and never touches permanent storage; idempotent |
| Frontend | Existing form retained as no-JS fallback; JavaScript uploads 2 MB chunks, shows percentage/status, resumes persisted sessions, retries failed chunks and disables duplicate submissions |
| Static checks | Python compilation, all templates parsed, route inspection and `node --check static/js/uploads.js` succeeded |
| Implementation smoke | Isolated temporary database/directories: start → 3 chunks (including repeated chunk) → status → complete → checksum/size/quota/temp-cleanup verified; also missing-chunk 409, missing-CSRF 400 and foreign-user 404 |
| Formal tests | **Not run** — pytest deferred by Stage 4 instructions; no pass result is claimed |
| Development database | Stage 4 implementation checks used temporary paths only; no live schema or data change |

## Stage 7 Verification Evidence

| Check | Actual Result |
|---|---|
| Scope | Administrator account creation and status/role/quota updates; no schema changes, no user deletion, no public-share behaviour change, no frontend changes |
| Endpoints | `GET /api/admin/overview`, `GET /api/admin/users`, `GET /api/admin/users/<id>`, `POST /api/admin/users`, `PATCH /api/admin/users/<id>` |
| Authorization | Every endpoint requires an administrator session; unauthenticated JSON requests return 401 and non-administrators receive 403 |
| CSRF | Mutating requests require the `X-CSRF-Token` header; missing or invalid tokens return 400 and leave data unchanged |
| Validation | JSON object required; empty bodies, unknown fields, invalid types, invalid roles and out-of-range quotas return 400; missing users return JSON 404 |
| Status and role | `is_active` accepts booleans or `0`/`1`; `role` accepts `user`/`admin`; disabling clears the session on the target's next request |
| Quota | `quota_bytes` accepts non-negative integers up to the SQLite signed 64-bit maximum; `0` restores the configured default; existing files and `used_bytes` are never modified |
| Protections | Administrators cannot disable themselves or remove their own administrator role; the last active administrator cannot be demoted or disabled (checked inside `BEGIN IMMEDIATE`) |
| Audit | Each changed field writes one `activity_logs` row in the same transaction with actor, target, action, before/after values and IP address; unchanged values write nothing |
| Atomicity | A forced audit-insert failure returns a generic 500 and rolls back the account change |
| Concurrency | Two administrators demoting each other leave exactly one active administrator; the losing request is rejected |
| Focused tests | `tests/test_admin_accounts.py`: **37 passed** |
| Full suite | `python -m pytest -q`: **103 passed** |
| Static checks | `python -m py_compile app/admin.py tests/test_admin_accounts.py` succeeded; route inspection confirmed the PATCH route |
| Development database | Verification used temporary test databases only; no live schema or data change |

## Stage 8 Verification Evidence

| Check | Actual Result |
|---|---|
| Baseline before Stage 8 | `python -m pytest -q`: **103 passed** |
| New Stage 8 tests | 85 tests in six modules; **84 passed, 1 skipped** (Windows symlink privilege) |
| Authentication/sessions | Registration normalisation, case-insensitive duplicates, password bounds, cookie flags, permanent session, logout CSRF, disabled/deleted session invalidation |
| Authorization | Page redirects vs JSON 401, non-admin 403, owner isolation on files/folders/tags/shares/versions |
| Administration | Create/enable/disable/role/quota, self-disable/self-demotion, last-admin and concurrent-demotion protections, atomic rollback |
| Audit/security logging | Actor, target, before/after, IP; share and recycle actions; login attempts with IP and user-agent |
| Files/quota/integrity | Upload/download bytes, SHA-256, allowed extensions, traversal names, quota, `MAX_CONTENT_LENGTH`, foreign folders, missing/unsafe physical objects |
| Folders/tags | Create/rename/move/duplicate/cycle guards, direct-child listing, search wildcard escaping, tag assignment/filter/removal and ownership |
| Resumable uploads | Start/status/chunk/complete, duplicate chunks, missing chunks, ownership, quota recheck, expiry, cleanup, backup-failure rollback |
| Versions/backups | Version listing, verified restore, damaged/missing backups, retention cap, `backup_checks`, used-bytes recalculation |
| Recycle bin | Soft delete, owner scoping, restore, 30-day expiry, missing/unsafe objects, permanent delete, purge, audit and quarantine rollback |
| Shares | Validation, expiry, revocation, owner scoping, minimal public metadata, public page/download, disabled owner unchanged, unsafe paths, XSS escaping |
| Failure injection | Forced audit/backup insert failures roll back database and restore/quarantine physical objects |
| Full suite after Stage 8 | `python -m pytest -q`: **187 passed, 1 skipped** |
| Static checks | `python -m compileall app tests` succeeded; `git diff --check` reported no whitespace errors |
| Data isolation | Temporary database, storage, backup and temporary-upload paths per test; no development data touched |
| Open risks | Normal-upload quota TOCTOU under true concurrency; JSON APIs may return framework HTML 500 on unexpected DB errors; no download checksum re-validation; no rate limiting/lockout; FR10 event logging incomplete; no folder deletion |

## Stage 1 Foundation Map

The schema provides the structural foundation for later stages but does not implement their behaviour:

- FR1, FR8, FR9 → `users`, `login_attempts`
- FR2, FR3, FR10 → `files`, `folders`, `tags`, `file_tags`, `activity_logs`
- FR4, FR5, FR11 → `file_versions`, `backup_checks`
- FR6, FR7 → `files.status`/`deleted_at`, `shares`
- FR12 → `upload_sessions`
- NFR1–NFR4 → constraints and supporting columns only; feature logic not implemented

Cross-user ownership is now enforced at the schema level for folders, files, tags, shares and upload sessions. Server-side ownership checks in application code remain mandatory in all later stages; the database constraints are additional defence, not a replacement.

## Maintenance Note

This matrix must be updated as each development stage is implemented and tested. Test evidence must reference real executed results; outstanding issues must be recorded as they are discovered. Requirements remain **Not started** until their feature logic exists and has been verified.
