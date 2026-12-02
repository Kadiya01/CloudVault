# Stage 9 Backend Report

Date: 2026-12-01
Repository: `C:\Users\JAKADIYA\Desktop\CloudVault`
Branch: `stage6-frontend-refinements`
HEAD at start: `c1c739e`
Schema: unchanged (`schema.sql`, 11 tables)

No commit, push, merge, reset, clean or branch switch was performed.

## Objective

Close the remaining backend production-readiness gaps:

- D3: unexpected database failures on JSON APIs returned HTML framework errors.
- D4: ordinary upload quota check was not atomic with the write.
- D5: downloads did not re-verify stored bytes against the accepted checksum.
- FR9: administrator user deletion was not implemented.
- FR10: upload, download, deletion and public share-access events were not all
  audited.
- Stage 9 documentation and Linux portability verification.

## Implementation

### D3 - JSON-safe error handling

Added `app/errors.py` and registered it from `app/__init__.py`.

- `sqlite3.Error` and `500` handlers roll back the request connection.
- `/api/` requests receive a generic JSON `500` body.
- HTML routes keep the rendered `error.html` page.
- SQL text, filesystem paths and tracebacks are not returned to clients.
- Server-side logging remains available via the Flask logger.

Tests: `tests/test_stage9_d3_errors.py` forces audit-insert failures on share
create/revoke, recycle permanent delete and soft delete, and verifies JSON
status/body, rollback and safe text.

### D4 - Atomic normal-upload quota

Changed `app/files.py::upload_file`.

- The upload body is still streamed to a temporary file first.
- Finalization now opens `BEGIN IMMEDIATE`, reads the quota, recalculates usage
  with `SUM(size_bytes)` from `files`, and only then moves the file and inserts
  the row.
- Over-quota uploads roll back and remove the temporary file.
- A failed file/backup/audit write removes the new permanent file and backup.

Tests: `tests/test_stage9_d4_quota.py` runs two simultaneous uploads against a
10-byte quota and asserts exactly one succeeds; a single over-quota upload leaves
no database row or physical object.

### D5 - Download integrity

Added `app/integrity.py` (`hash_file`, `verify_file`) and used it in:

- `app/files.py::download_file` for private downloads.
- `app/shares.py::download_shared_file` for public shares.
- `app/shares.py::_public_share` now selects the stored checksum for
  verification, but public metadata still exposes only filename, size, MIME type
  and expiry.

Missing, malformed, size-mismatched or hash-mismatched objects are refused.
Private downloads flash an error and redirect; public downloads return `404`.
Stored checksum metadata is never rewritten.

Tests: `tests/test_stage9_d5_integrity.py` covers valid/tampered/missing/
checksum-null objects for private and public downloads.

### FR9 - Administrator account deletion

Added `DELETE /api/admin/users/<int:user_id>` in `app/admin.py`.

- Admin-only JSON endpoint with CSRF protection.
- Self-deletion and deleting the last active administrator return `409`.
- The acting administrator is re-read inside `BEGIN IMMEDIATE`, preventing
  concurrent mutual-admin deletion from removing both accounts.
- Owned physical directories are quarantined with `os.replace` before the
  database delete: `storage/<id>`, `backup/<id>` and the user's temporary upload
  session directories.
- Database failure or audit failure restores quarantined objects.
- After commit, quarantined objects are purged; failures are reported through
  `cleanup_complete`/`cleanup_failures` and a best-effort
  `admin_user_delete_cleanup_failed` audit row.
- `admin_user_deleted` is written in the same transaction as the delete and
  records counts/usernames only, not paths or tokens.
- Frontend confirmation was added to `templates/admin_user_detail.html` and
  `static/js/admin.js`.

Tests: `tests/test_stage9_account_deletion.py` covers success/orphan cleanup,
self/last-admin rejection, missing/unauth/non-admin/CSRF failures, concurrent
same-target deletion, concurrent mutual-admin deletion, forced database failure
with quarantine restore, cleanup-failure reporting, and preservation of prior
audit history with `user_id` nulled by the schema.

### FR10 - Audit events

Added `app/audit.py`.

- `record_activity` inserts inside the caller's transaction.
- `try_record_activity` commits best-effort and rolls back/logs on failure for
  read events.

Events added:

- `file_uploaded` (`source=direct` and `source=resumable`) atomically.
- `file_soft_deleted` atomically.
- `file_downloaded` best-effort after integrity verification.
- `public_share_opened` and `public_share_downloaded` best-effort, anonymous
  actor, no share token in details.
- `admin_user_deleted` atomically; cleanup failure event best-effort.

Tests: `tests/test_stage9_audit.py` verifies event fields, atomic rollback for
mutations, and that logging failures never block downloads/public bytes.

### Documentation

Updated:

- `README.md`: Stage 1-9 summary, routes, deletion, auditing, integrity,
  current test result, layout.
- `REQUIREMENTS_TRACEABILITY_MATRIX.md`: Stage 9 summary, FR8/FR9/FR10 verified
  status, NFR5 Windows evidence/Linux pending, Stage 9 evidence section.
- `docs/API.md`, `docs/DEPLOYMENT.md`, `docs/ACCOUNT_DELETION.md`,
  `docs/BACKUP_RETENTION.md`, `docs/AUDIT.md`.

## Schema and migration

No schema changes were required or made. Existing foreign keys support deletion:

- files, folders, tags, shares, upload sessions cascade from `users`.
- `activity_logs.user_id` and `login_attempts.user_id` use `ON DELETE SET NULL`,
  preserving audit history.

No migration step is required for this stage.

## Verification

| Command | Result |
|---|---|
| `venv\Scripts\python.exe -m pytest -q tests\test_stage9_d3_errors.py tests\test_stage9_d4_quota.py tests\test_stage9_d5_integrity.py tests\test_stage9_audit.py tests\test_stage9_account_deletion.py` | **28 passed in 60.04s**, exit 0 |
| `venv\Scripts\python.exe -m pytest -q tests\test_stage8_files.py tests\test_stage8_shares.py tests\test_stage8_uploads.py tests\test_admin_accounts.py tests\test_stage8_recycle_bin.py tests\test_auth.py` | **117 passed, 1 skipped in 274.30s**, exit 0 |
| `venv\Scripts\python.exe -m pytest -q` | **215 passed, 1 skipped in 194.11s**, exit 0 |
| `venv\Scripts\python.exe -m compileall -q app tests` | exit 0 |
| `git diff --check` | exit 0; one unrelated existing CRLF advisory for `browser_evidence/browser_test_summary.json` |
| `wsl.exe -l -v` / `wsl.exe --status` | no WSL distribution (exit 1 / exit 50) |
| Docker runtime | not available |

The single skip is the existing Windows symbolic-link privilege test.

## Linux status

Linux was **not verified** in this environment. Exact commands for a Linux host
are recorded in `docs/DEPLOYMENT.md`; NFR5 remains **In progress** until they
are executed and recorded.

## Remaining limitations

- Linux full-suite execution pending.
- No automatic audit/retention scheduler or admin audit viewer.
- `backup/` remains same-host; no off-site disaster recovery.
- Account deletion removes application data and owned directories, not host
  backups, snapshots, logs or external copies.
- Concurrency coverage is targeted (two-thread quota, admin demotion,
  same-target deletion, mutual deletion), not a load/stress benchmark.
- Symbolic-link test remains skipped on this Windows configuration.

## Working tree note

No commit was made. The working tree contains the Stage 9 backend changes plus
pre-existing uncommitted frontend/browser-evidence and CSS changes from earlier
work; those were not modified as part of this Stage 9 backend patch except for
`static/js/admin.js` and `templates/admin_user_detail.html`.
