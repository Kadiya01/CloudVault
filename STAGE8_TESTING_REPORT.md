# CloudVault Stage 8 — Intensive Testing Report

Date: 2026-11-28 (local run 2026-11-30)
Environment: Windows PowerShell 5.1, Flask test client, SQLite, isolated temporary directories.
Scope: Stages 1–7 functionality, with emphasis on Stage 6/7 preservation and security.

## 1. Test execution report

| Step | Command | Result |
|---|---|---|
| Baseline | `python -m pytest -q` | 103 passed (164.05 s) |
| New Stage 8 modules | `python -m pytest tests/test_stage8_*.py -q` | 84 passed, 1 skipped |
| Full suite after additions | `python -m pytest -q` | **187 passed, 1 skipped** (153.12 s) |
| Compilation | `python -m compileall -q app tests` | exit 0 |
| Whitespace/diff | `git diff --check` | exit 0 (CRLF warnings only) |

The skipped test is `test_symlinked_public_file_is_rejected_when_supported`; the
environment could not create a symbolic link. Path-traversal rejection is still
covered by non-symlink tests.

New Stage 8 files:

| File | Tests | Result |
|---|---|---|
| `tests/stage8_helpers.py` | shared helpers | n/a |
| `tests/test_stage8_auth.py` | 17 | 17 passed |
| `tests/test_stage8_files.py` | 22 | 22 passed |
| `tests/test_stage8_recycle_bin.py` | 11 | 11 passed |
| `tests/test_stage8_shares.py` | 16 | 15 passed, 1 skipped |
| `tests/test_stage8_backups_admin.py` | 10 | 10 passed |
| `tests/test_stage8_uploads.py` | 9 | 9 passed |

## 2. Feature-by-feature test matrix

| Requirement | Areas exercised | Evidence |
|---|---|---|
| Authentication/registration/login/logout/session | Round trip, case-insensitive uniqueness, whitespace normalisation, password bounds, hostile usernames, cookie flags, permanent session, logout CSRF, disabled/deleted user session clearing | `test_stage8_auth.py` |
| Authorization/admin restrictions | Page redirect vs JSON 401, 403 for normal users, owner isolation on files/folders/tags/shares/versions, unauth API contract, 405/404 | `test_stage8_auth.py`, `test_stage8_files.py` |
| Account creation/enable/disable/role/quota | Create, enable, disable, promote/demote, quota set/reset, unchanged-value no-op, validation, duplicate detection | `test_admin_accounts.py`, `test_stage8_backups_admin.py` |
| Self/last-admin protections | Self-disable, self-demotion, last-active-admin rule, two admins demoting each other | `test_admin_accounts.py` |
| Concurrency/rollback | Serialised admin updates, audit-failure rollback, backup-failure rollback, recycle quarantine rollback | `test_admin_accounts.py`, `test_stage8_recycle_bin.py`, `test_stage8_uploads.py` |
| Audit logging | Actor, target, action, before/after JSON, IP, share/recycle actions, login attempts with IP/UA | `test_stage8_backups_admin.py`, `test_stage8_auth.py`, `test_stage8_shares.py` |
| Files/upload/download/versioning/quota/integrity | Byte-exact download, SHA-256, extension/traversal rejection, empty/oversize, quota, foreign folders, missing/unsafe physical paths, version restore, damaged/missing backups, 5-version cap | `test_stage8_files.py` |
| Resumable uploads | Start/status/chunk/complete, duplicate chunks, missing chunks, ownership, quota recheck, expiry, cleanup, rollback | `test_stage8_uploads.py` |
| Folders/tags/organisation | Create/rename/move/duplicate/cycle, direct-child listing, search wildcard escaping, tag assign/filter/remove, ownership, length limits | `test_stage8_files.py` |
| Recycle bin/expiry/permanent deletion | Soft delete, usage retention, owner scope, restore, 30-day expiry, missing/unsafe objects, permanent delete, purge boundary, quarantine rollback | `test_stage8_recycle_bin.py` |
| Shares/expiry/revocation/public | Validation, creation audit, owner scope, expired/revoked/unavailable flags, minimal metadata, public page/download, disabled owner unchanged, XSS escaping, unsafe paths | `test_stage8_shares.py` |
| Backups/security logging | Overview aggregates, damaged/missing backup counts, failed-login window, login metadata | `test_stage8_backups_admin.py`, `test_stage8_auth.py` |
| Malformed input/failures | Non-JSON bodies, wrong types, invalid pagination/filters, unknown fields/records, forced DB failures | all Stage 8 modules |
| Regression/data consistency | `used_bytes` equals file sum, cascades remove versions/tags/shares, orphan checks, existing 103 tests unchanged | `test_stage8_backups_admin.py`, full suite |

## 3. Security test report

| Control | Result |
|---|---|
| Session invalidation on disable/delete | Pass — session cleared on next request; API returns 401 |
| CSRF on every mutation | Pass — `/api/` mutations without token return 400 after auth; pages return 400 |
| Role-based access | Pass — normal users get 403 on admin pages/APIs; pages redirect unauthenticated users |
| Ownership isolation | Pass — foreign file/folder/tag/version/share access returns 404; listings are owner-scoped |
| Path traversal/symlinks | Pass — unsafe stored names rejected by downloads, versions, shares and recycle bin; symlink test skipped only where OS denied link creation |
| Password handling | Pass — hashes only, generic login errors, no password/hash in API or HTML responses |
| Public share disclosure | Pass — only filename/size/MIME/expiry; no tokens, paths, owner IDs or hashes |
| Public share XSS | Pass — hostile filenames are HTML-escaped; downloads remain `attachment` |
| Audit atomicity | Pass — forced audit failures roll back DB and restore/quarantine files |
| Admin protections | Pass — self-disable/self-demotion blocked; last active admin preserved, including concurrency |
| Security logging | Improved — login IP/UA now recorded for unrecognised agents (fix D1) |

## 4. Regression report

- All 103 pre-existing tests still pass; no existing assertion was weakened or removed.
- Baseline vs final: 103 passed → 187 passed, 1 skipped (84 new passing + 1 skip).
- No schema changes; no change to routes or accepted Stage 6 public-share behaviour.
- Stage 6/7 application modules (`shares.py`, `recycle_bin.py`, static/templates) were not modified during Stage 8.
- Test isolation fixed (D2): the shared fixture previously pointed storage/backup/temp at project directories. It now uses per-test temporary directories, so file tests cannot touch project data.
- Documentation updated: README test status, RTM Stage 8 evidence.

## 5. Defect list

| ID | Severity | Status | Description / reproduction |
|---|---|---|---|
| D1 | Low | **Fixed** | `login_attempts.user_agent` was `NULL` for any client string Werkzeug could not classify, because `request.user_agent` is falsy for unrecognised agents. Repro: POST `/login` with `User-Agent: Stage8-Agent/1.0`; before fix the row's user_agent was NULL. Root cause in `app/auth.py::record_login_attempt`. |
| D2 | Medium (test infrastructure) | **Fixed** | The `app` pytest fixture created the temp database but left `STORAGE_DIR`, `BACKUP_DIR` and `TEMPORARY_UPLOADS_DIR` pointing at the real project. New upload tests would have written real project storage. Repro: inspect `app.config` under the old fixture. Fixed in `tests/conftest.py`. |
| D3 | Low | Open | JSON mutation endpoints in `app/recycle_bin.py` and `app/shares.py` re-raise uncaught `sqlite3` errors after rollback, so an unexpected DB failure returns a framework HTML 500 rather than JSON. Repro: add a `BEFORE INSERT` trigger on `activity_logs` that inserts into a missing table, then call permanent delete / share create. Data remains consistent. Not changed to avoid altering accepted Stage 6 behaviour; recommend a JSON error handler. |
| D4 | Low/Medium | Open (analytical) | Ordinary `/files/upload` reads `used_bytes` and checks quota before its insert transaction; two truly concurrent normal uploads can both pass and temporarily exceed quota. Resumable uploads are serialised by their write-first flow. Not reproduced deterministically. |
| D5 | Low | Open | Downloads serve stored bytes without re-hashing. A physically tampered current file is downloaded as-is; version listing reports `damaged`, but download does not block. |
| D6 | Informational | Open | FR10 remains incomplete: uploads, downloads, soft deletes and public share access are not logged; there is no rate limiting/account lockout; folder deletion is not implemented. These are scope gaps, not regressions. |

No critical or high-severity defects were found.

## 6. Fixes applied and regression tests

1. `app/auth.py` — record the raw user-agent string:
   `user_agent = request.user_agent.string or None`.
   Regression test: `tests/test_stage8_auth.py::test_login_records_client_metadata`.
2. `tests/conftest.py` — isolate storage, backup and temporary-upload directories under `tmp_path`.
   Covered by the entire file/upload Stage 8 suite (no project writes).

## 7. Exact final results

```
python -m pytest -q
187 passed, 1 skipped in 153.12s
```

```
python -m compileall -q app tests   # exit 0
git diff --check                    # exit 0 (CRLF warnings only)
```

## 8. Remaining risks and limitations

- D3–D6 above remain open; none compromise data integrity in tested flows.
- No load/concurrency stress beyond two-thread admin demotion and transactional rollback.
- Symbolic-link rejection was not executable in this Windows environment (test skipped); traversal rejection was verified separately.
- Real-world behaviour behind a reverse proxy, HTTPS/Secure cookies, email, and off-site backup is out of scope.
- Pre-existing untracked browser/E2E artifacts (`browser_evidence/`, `run_browser_interaction_tests.js`, `test_playwright_chrome.png`, `test_stage8_e2e.py`) were left untouched; they are not part of the pytest suite.
