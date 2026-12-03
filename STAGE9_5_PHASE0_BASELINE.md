# Stage 9.5 Phase 0 Baseline Report

Date: 2026-12-01  
Scope: inspection only. No application code, schema, tests, evidence, or Git
history was modified. This report is a new file.

## 1. Repository state

| Item | Actual value |
|---|---|
| Project path | `C:\Users\JAKADIYA\Desktop\CloudVault` |
| Branch | `stage6-frontend-refinements` |
| HEAD | `c1c739eab563c6a91fc8bc3bc9f32469c67215f7` |
| HEAD subject | `Complete admin workflows, frontend refinements, and Stage 8 tests` |
| HEAD date | 2026-11-30 08:52:49 +0100 |
| Schema file | `schema.sql` not modified; 11 `CREATE TABLE` statements present |
| Git operations | None performed |
| Environment | Windows 10.0.19045 / Python 3.14.10 / Flask 3.1.3 / pytest 8.4.2 |

The working tree is not clean. `git status --short` reported **53 modified
tracked files** and **18 untracked entries** at inspection time. All existing
work and evidence were preserved.

## 2. Modified and untracked files

### Modified tracked files (53)

Application, docs and tests:

- `README.md`
- `REQUIREMENTS_TRACEABILITY_MATRIX.md`
- `app/__init__.py`
- `app/admin.py`
- `app/files.py`
- `app/shares.py`
- `app/uploads.py`
- `tests/stage8_helpers.py`

Frontend:

- `static/css/admin.css`
- `static/css/app.css`
- `static/js/admin.js`
- `static/js/recycle_bin.js`
- `static/js/shares.js`
- `static/js/uploads.js`
- `templates/admin.html`
- `templates/admin_user_detail.html`
- `templates/admin_users.html`

Existing browser evidence (36 tracked files, preserved unchanged by this phase):

- `browser_evidence/A11Y_escape_dismiss.png`
- `browser_evidence/A1_login_page.png`
- `browser_evidence/A2_invalid_credentials_filled.png`
- `browser_evidence/A3_invalid_login_flash.png`
- `browser_evidence/A5_admin_logged_in.png`
- `browser_evidence/A6_logged_out.png`
- `browser_evidence/B1_admin_dashboard.png`
- `browser_evidence/B2_admin_metrics.png`
- `browser_evidence/B3_user_directory.png`
- `browser_evidence/B4_directory_search.png`
- `browser_evidence/B5_directory_role_filter.png`
- `browser_evidence/B7_user_detail_dialog.png`
- `browser_evidence/C1_create_user_modal.png`
- `browser_evidence/C3_validation_error.png`
- `browser_evidence/C4_valid_create_form.png`
- `browser_evidence/C5_user_created_in_directory.png`
- `browser_evidence/C6_user_detail_dialog.png`
- `browser_evidence/D10_quota_updated_display.png`
- `browser_evidence/D1_disable_confirm_modal.png`
- `browser_evidence/D3_account_disabled.png`
- `browser_evidence/D4_account_re_enabled.png`
- `browser_evidence/D5_promote_confirm_modal.png`
- `browser_evidence/D6_user_promoted_admin.png`
- `browser_evidence/D7_user_demoted_back.png`
- `browser_evidence/D8_set_quota_zero_modal.png`
- `browser_evidence/D9_quota_default_display.png`
- `browser_evidence/E1_self_disable_rejected.png`
- `browser_evidence/E2_self_demote_rejected.png`
- `browser_evidence/F1_recycle_bin_page.png`
- `browser_evidence/G1_shares_page.png`
- `browser_evidence/G4_public_share_404.png`
- `browser_evidence/H1_files_dashboard.png`
- `browser_evidence/RESP_1280_desktop.png`
- `browser_evidence/RESP_375_mobile.png`
- `browser_evidence/RESP_768_tablet.png`
- `browser_evidence/browser_test_summary.json`

### Untracked entries (18)

- `STAGE9_BACKEND_REPORT.md`
- `STAGE9_FRONTEND_REPORT.md`
- `app/audit.py`
- `app/errors.py`
- `app/integrity.py`
- `browser_evidence/optionA_admin_overview_light.png`
- `browser_evidence/optionA_admin_users_light.png`
- `browser_evidence/optionA_dialog_light.png`
- `browser_evidence/optionA_login_light.png`
- `browser_evidence_stage9/` (including screenshots, `temp_files/`, and
  `stage9_browser_summary.json`)
- `docs/`
- `run_stage9_browser_tests.js`
- `templates/_admin_delete_dialog.html`
- `tests/test_stage9_account_deletion.py`
- `tests/test_stage9_audit.py`
- `tests/test_stage9_d3_errors.py`
- `tests/test_stage9_d4_quota.py`
- `tests/test_stage9_d5_integrity.py`

Attribution of frontend vs backend changes is inferred from the two Stage 9
reports; no commit history was rewritten or used to discard anything.

## 3. Documented Stage 9 implementation status

The following is **inspection and documented evidence**, not an independent
Phase 0 execution result.

| Area | Actual implementation observed | Documented result |
|---|---|---|
| D3 safe DB errors | `app/errors.py` registers `sqlite3.Error` and `500` handlers; API paths return JSON, HTML paths render `error.html`; request connection is rolled back | Backend report: D3 fixed; 5 focused test areas documented |
| D4 normal quota | `app/files.py::upload_file` opens `BEGIN IMMEDIATE` before quota read, recalculates `SUM(size_bytes)`, then writes/uploads | Backend report: D4 fixed; `tests/test_stage9_d4_quota.py` covers two normal uploads against 10-byte quota |
| D4 resumable quota | `app/uploads.py::complete_upload` opens `BEGIN IMMEDIATE`, recalculates usage from `files`, and rechecks quota before insert | Frontend report: D4-RACE browser test failed to capture Tab 1 status |
| D5 download integrity | `app/integrity.py` verifies SHA-256 and size; used by private download and public share download | Backend report: D5 fixed; focused tests documented |
| FR9 admin deletion | `app/admin.py` has `DELETE /api/admin/users/<id>`; revalidates actor under lock; blocks self/last-admin; quarantines and purges storage/backup/session directories; writes `admin_user_deleted` | Backend report and frontend report: deletion workflows documented; frontend browser deletion checks all passed |
| FR10 audit | `app/audit.py` has atomic `record_activity` and best-effort `try_record_activity`; upload/soft-delete/download/public-share events are wired | Backend report and RTM: FR10 marked Verified from automated tests |
| Upload progress UI | `static/js/uploads.js` sets percentage/bar/`aria-valuenow`; updates from received bytes; shows 99% while finalizing; sets 100% on server success | RTM: NFR4 remains Implemented, unverified; no large-file browser progress evidence found |
| Frontend deletion | Shared `templates/_admin_delete_dialog.html` plus `static/js/admin.js` two-step typed-username/final-checkbox flow; exposed on directory modal and detail page; self-deletion hidden | Frontend report: deletion UI checks passed; physical-device checks not performed |

## 4. Existing test results as documented

### Backend report

| Command | Documented result |
|---|---|
| Stage 9 focused tests | 28 passed in 60.04s |
| Regression subset | 117 passed, 1 skipped in 274.30s |
| Full suite | 215 passed, 1 skipped in 194.11s |
| `compileall -q app tests` | exit 0 |
| `git diff --check` | exit 0 (one unrelated CRLF advisory) |

The single skip is the existing Windows symbolic-link privilege test.

### Frontend report

- Browser matrix: 33 of 34 checks passed.
- `D4-RACE`: failed to capture a final status for Tab 1 (`null`); Tab 2 showed
  `error`. The report attributes this to `window.location.reload()` clearing the
  page before the second tab finished.
- Physical Android/iOS: **NOT VERIFIED**; no devices connected.
- Responsive emulation at 1280, 768 and 375 px passed with no horizontal
  overflow.
- Existing evidence: `browser_evidence_stage9/stage9_browser_summary.json`, 20
  screenshot/evidence files plus `temp_files/`.

These results were read from reports and evidence; they were not re-executed in
Phase 0.

## 5. Differences and cautions found during inspection

1. **D4 browser coverage is not the normal-upload path.** The Stage 9 browser
   concurrent test drives the resumable upload API (`/api/uploads/*`), while the
   D4 defect and backend fix concern ordinary `POST /files/upload`. The browser
   test cannot by itself prove normal-upload quota safety.
2. **D4-RACE evidence is incomplete, not proved a pure script artifact.** The
   recorded result is Tab 1 `null`, Tab 2 `error`, with no captured final
   database usage, accepted-file count, physical size, or response bodies. The
   report's statement that backend protection worked is an inference; Phase 1
   must verify it independently.
3. **NFR4 remains unverified.** The browser evidence shows a 0% quota rejection
   and a successful small upload, but no captured progression of percentages for
   a sufficiently large file and no timing evidence that progress corresponds to
   actual upload activity.
4. **RTM statuses are prior evidence, not final acceptance.** FR8, FR9 and FR10
   are marked Verified from Stage 9 automated tests; Phase 5 must reconcile them
   against actual implementation and available evidence.
5. **Frontend/backend report boundaries differ, without contradiction.**
   `STAGE9_FRONTEND_REPORT.md` says no backend Python files were modified by the
   frontend work, while the working tree contains backend files modified by the
   separate backend stage. The frontend deletion workflow is now broader than
   the backend report's description: it uses a shared modal on both the user
   directory and the standalone detail page.
6. **NFR2 and NFR5 remain environment-limited.** Responsive emulation is not
   physical-device testing, and Windows execution does not establish Linux
   portability. Phase 3 and Phase 4 must recheck availability and record the
   exact blocker if still unavailable.
7. **The browser summary contains expected negative-test console responses.**
   The recorded 404/409 console entries correspond to intended negative checks,
   but they should not be cited as proof of a clean production console.

## 6. Outstanding verification requirements

- D4-RACE: synchronized, repeated normal-upload requests with response bodies,
  status codes, file sizes, quota, final DB usage and accepted file count.
- NFR4: large-file actual browser upload with captured progress updates,
  completion confirmation and upload-error handling.
- NFR2: real Android/iOS browser checks if hardware becomes available; otherwise
  retain NOT VERIFIED and the documented checklist.
- NFR5: genuine Linux environment execution; recheck WSL distribution and
  Docker availability in Phase 4.
- Phase 5: independent full regression, compilation, diff/whitespace check, and
  FR1-FR13/NFR1-NFR5 reconciliation.
- Phase 6: final acceptance report, RTM evidence updates, and final test
  evidence document.

## 7. Phase 0 conclusion

**Phase 0 inspection: COMPLETE.** The expected Stage 9 backend and frontend work
is present in the working tree, with the reports and evidence described above.
No application code, schema, tests, Git history or existing evidence was
modified.

**Final acceptance: NOT DETERMINED.** D4-RACE, NFR4, NFR2 and NFR5 remain
outstanding. Phase 0 does not establish PASS for any acceptance area.

Awaiting approval before Phase 1.
