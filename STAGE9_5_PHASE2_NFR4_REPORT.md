# Stage 9.5 Phase 2: NFR4 Upload Progress Report

Date: 2026-12-01  
Status: **PASS**  
Application code changed: **No**  
Schema changed: **No**  
Existing evidence changed: **No**

## Scope

Independently verify NFR4 in a real browser:

- visible progress for a large file;
- confirmation after completion;
- visible error handling for a rejected upload.

The test used an isolated CloudVault server and temporary database. The
development database and project storage were not touched.

## Environment

| Item | Value |
|---|---|
| Browser | Google Chrome 158.0.8127.38 via Playwright |
| Server | `http://127.0.0.1:5014`, isolated temporary database/storage |
| Test user | `phase2user`, 10 MiB quota, no initial files |
| Large file | `phase2_large_8mb.txt`, 8,388,608 bytes |
| Error file | `phase2_error_3mb.txt`, 3,145,728 bytes |
| Network shaping | 600 ms test delay before each browser chunk request |
| Test duration | 15,325 ms for successful upload |

The 600 ms delay was injected by the test harness only, to make intermediate
progress states observable. It did not change the application, server, chunk
size, or database.

## Results

### Large-file progress

The 8 MiB file was uploaded as four 2 MiB chunks. The browser displayed:

| Observed state | Percentage | ARIA value | Bar width | Status text |
|---|---:|---:|---|---|
| After chunk 1 | 25% | 25 | 25% | Uploading chunk 2 of 4... |
| After chunk 2 | 50% | 50 | 50% | Uploading chunk 3 of 4... |
| After chunk 3 | 75% | 75 | 75% | Uploading chunk 4 of 4... |
| Finalizing | 99% | 99 | 99% | Finalizing upload... |
| Complete | 100% | 100 | 100% | Upload complete: phase2_large_8mb.txt |

The observer also captured the sequence from `Ready.` and
`Starting upload...` through each chunk. The upload panel remained visible,
the filename was correct, and Resume/Retry stayed hidden during the active
upload.

The network log confirms four chunk requests of exactly **2,097,152 bytes**
each, followed by the successful completion request:

| Method | Endpoint | Status |
|---|---|---|
| POST | `/api/uploads/start` | 201 |
| PUT | `/api/uploads/<id>/chunk/0` | 200 |
| PUT | `/api/uploads/<id>/chunk/1` | 200 |
| PUT | `/api/uploads/<id>/chunk/2` | 200 |
| PUT | `/api/uploads/<id>/chunk/3` | 200 |
| POST | `/api/uploads/<id>/complete` | 201 |

Completion evidence:

- final percentage: **100%**;
- final ARIA value: **100**;
- final status state: **success**;
- final message: `Upload complete: phase2_large_8mb.txt`;
- after reload, the file was listed in My Files;
- server database contained exactly one active 8,388,608-byte file;
- `users.used_bytes` was 8,388,608 bytes;
- the upload session was `completed` with 4 chunks and 8,388,608 bytes;
- exactly one `file_uploaded` audit entry existed;
- no temporary `.part` files remained.

### Error handling

The 3 MiB file exceeded the remaining 2 MiB quota. The browser displayed:

- percentage: **0%**;
- ARIA value: **0**;
- bar width: **0%**;
- state: **error**;
- message: `Upload rejected: This upload would exceed your storage quota. No file was saved.`;
- Resume and Retry both hidden;
- the rejected filename was not present in the file table;
- server returned `409` on `/api/uploads/start`;
- no second database file or storage object was created.

The observed browser console contained exactly one expected resource error for
the deliberate `409` response; there were no page errors or unexpected console
errors.

## Observation

During finalization, the displayed value briefly moved from `100%` after the
last chunk to `99%` with `Finalizing upload...`, then returned to `100%` on
success. This is a minor display nuance caused by the explicit finalization
state. It does not prevent accurate large-file progress, completion
confirmation, or error handling. No application correction is proposed in this
phase.

## Evidence

JSON:

- `stage9_5_evidence/phase2_nfr4_browser.json`

Screenshots:

- `stage9_5_evidence/phase2/01_progress_25.png`
- `stage9_5_evidence/phase2/02_progress_50.png`
- `stage9_5_evidence/phase2/03_progress_75.png`
- `stage9_5_evidence/phase2/04_upload_success_100.png`
- `stage9_5_evidence/phase2/05_upload_listed_after_reload.png`
- `stage9_5_evidence/phase2/06_upload_quota_error.png`

## Conclusion

**NFR4: PASS.** Real-browser evidence shows incremental progress for an 8 MiB
large file, a successful 100% completion state with the file listed after
reload, and correct visible handling of a quota-rejected upload. No application
or schema change was required.

Awaiting approval before Phase 3 (NFR2 physical-device verification).
