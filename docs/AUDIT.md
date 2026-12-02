# Audit logging (FR10)

Audit rows live in `activity_logs` (application events) and `login_attempts`
(authentication attempts). Both are append-only by application convention.

## Recorded fields

`activity_logs` rows contain the acting `user_id` (nullable for anonymous public
share access), action, entity type/id, compact JSON `details`, client IP and the
schema timestamp. `details` never contains share tokens or filesystem paths.

## Actions

| Action | Trigger | Commit policy |
|---|---|---|
| `file_uploaded` | Completed normal or resumable upload (`source` = `direct`/`resumable`) | Same transaction as the file row |
| `file_soft_deleted` | Move to recycle bin | Same transaction as the status update |
| `file_downloaded` | Private download passed integrity verification | Best-effort after verification |
| `public_share_opened` | Public share page loaded successfully | Best-effort; anonymous actor |
| `public_share_downloaded` | Public download passed integrity verification | Best-effort; anonymous actor |
| `file_permanently_deleted` | Recycle-bin permanent delete | Same transaction |
| `share_created` / `share_revoked` | Share lifecycle | Same transaction |
| `admin_user_created` | Admin creates an account | Same transaction |
| `admin_user_enabled` / `admin_user_disabled` | Status change | Same transaction |
| `admin_user_role_changed` / `admin_user_quota_changed` | Field change | Same transaction |
| `admin_user_deleted` | Permanent account deletion | Same transaction as delete |
| `admin_user_delete_cleanup_failed` | Post-commit purge failure | Best-effort separate transaction |

## Guarantees

- Mutation audits commit atomically with the mutation. A forced audit failure
  rolls the mutation back (tested for uploads, soft deletion, shares, recycle
  permanent deletion and administrator deletion).
- Download/public-share audits are best-effort: a logging failure is rolled
  back, logged server-side, and the file/page is still served.
- Integrity failures do not emit a success audit event.
- `login_attempts` records success/failure, IP and User-Agent; passwords are
  never recorded.
- No automatic audit retention, export UI or admin viewer exists. Deployments
  must define retention, privacy and archival handling for these tables.
