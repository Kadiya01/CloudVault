# Stage 9.5 Phase 1: D4-RACE Verification Report

Date: 2026-12-01  
Status: **PASS**  
Application code changed: **No**  
Schema changed: **No**  
Existing evidence changed: **No**

## Scope

Independently verified that synchronized, independent uploads cannot both pass
the per-user quota. Two code paths were tested:

1. ordinary `POST /files/upload`;
2. resumable `POST /api/uploads/<id>/complete`.

Each run used an isolated temporary SQLite database, a fresh user, a 1,000-byte
quota, and two simultaneous 600-byte uploads. Exactly one upload can fit.

## Method

- Direct-upload scenario: two independent Flask test clients; `threading.Barrier(2)`
  released immediately before each `POST /files/upload`.
- Resumable scenario: two independent sessions and clients; both 600-byte chunks
  were uploaded before a `threading.Barrier(2)` released both `/complete` calls.
- Each scenario was repeated 20 times with a fresh user.
- Captured per request: HTTP status, success/quota markers, response excerpt,
  exceptions.
- Captured per run: quota, accepted file count, `users.used_bytes`, sum of
  `files.size_bytes`, physical file names/sizes, temporary `.part` files, audit
  `file_uploaded` count, and upload-session state.
- Normal-upload evidence also checked that no `.part` file remained.

Commands:

```text
venv\Scripts\python.exe C:\Users\JAKADIYA\AppData\Local\Temp\opencode\stage9_5_phase1_d4_race.py
venv\Scripts\python.exe -m pytest tests\test_stage9_d4_quota.py -q
```

## Results

### Direct `POST /files/upload`

| Measure | Result |
|---|---|
| Runs | 20 |
| Passed | 20 |
| Failed | 0 |
| Accepted per run | exactly 1 |
| Final DB file count | 1 in every run |
| Final DB `used_bytes` | 600 in every run |
| Final DB sum of sizes | 600 in every run |
| Physical file count | 1 in every run |
| Physical file size | 600 bytes in every run |
| Remaining `.part` files | none |
| Audit `file_uploaded` entries | 1 in every run |
| HTTP errors / exceptions | none |

Both responses are HTTP 200 because the normal form redirects after processing.
One body contains the success message; the other contains the quota-rejection
message. No run accepted both uploads or exceeded quota.

### Resumable `/api/uploads/<id>/complete`

| Measure | Result |
|---|---|
| Runs | 20 |
| Passed | 20 |
| Failed | 0 |
| HTTP status set | `{201, 409}` in every run |
| Accepted per run | exactly 1 |
| Rejected per run | exactly 1 |
| Final DB file count | 1 in every run |
| Final DB `used_bytes` | 600 in every run |
| Final DB sum of sizes | 600 in every run |
| Physical file count | 1 in every run |
| Physical file size | 600 bytes in every run |
| Audit `file_uploaded` entries | 1 in every run |
| HTTP errors / exceptions | none |

The rejected session remained `in_progress` with its 600-byte chunk recorded.
That is session state, not an accepted file; it remains eligible for normal
expired-session cleanup. The database and storage contained exactly one accepted
600-byte file.

### Focused automated test

`tests/test_stage9_d4_quota.py`: **2 passed in 4.37s**.

## Artifact reconciliation

The prior browser `D4-RACE` result was recorded as `Tab1: null, Tab2: error`.
Inspection of `run_stage9_browser_tests.js` shows that Tab 1 reloads the page
after its upload succeeds, while Tab 2 finishes afterward; the script then reads
Tab 1's upload-status attribute after the reload. That explains the `null`
status. The browser test did not capture final database usage, accepted-file
count, or physical size.

The independent Phase 1 test exercises the same quota contention without the
reload artifact and verifies final database and storage state. Its result shows
**no genuine D4 race** on either upload path. The prior browser result was an
evidence-capture artifact, not a backend quota failure.

## Evidence

- `stage9_5_evidence/phase1_d4_race.json` contains all 40 runs, per-client
  results, final state, and invariant outcomes.
- Summary: 20/20 direct runs passed; 20/20 resumable runs passed; overall PASS.

## Conclusion

**D4-RACE: PASS.** Synchronized direct and resumable uploads accepted exactly one
file, preserved quota at 1,000 bytes, stored 600 bytes, created one audit event,
and left no extra accepted physical file in every one of 40 repeated contention
runs.

No application correction is required for D4. Awaiting approval before Phase 2.
