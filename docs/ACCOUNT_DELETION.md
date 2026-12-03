# Administrator account deletion (FR9)

`DELETE /api/admin/users/<id>` permanently deletes a non-self account and its
owned content. It is available only to an authenticated active administrator and
requires the `X-CSRF-Token` header.

## Protections

- Self-deletion returns `409`.
- Deleting the last active administrator returns `409`.
- The acting administrator is re-read inside `BEGIN IMMEDIATE`, so two
  administrators deleting each other concurrently cannot remove both.
- Missing targets return `404`; unauthenticated requests `401`; non-admins
  `403`; missing/invalid CSRF `400`.

## What is removed

The database schema cascades owned rows when the `users` row is deleted:

- files and their `file_versions`
- folders, tags and `file_tags`
- shares and upload sessions

`activity_logs.user_id` and `login_attempts.user_id` use `ON DELETE SET NULL`, so
audit history is preserved without retaining the deleted account identity in
that column. The `admin_user_deleted` row records the acting administrator,
target id, target username and counts only; it stores no physical paths or share
tokens.

Owned physical locations are removed:

- `storage/<user_id>/`
- `backup/<user_id>/`
- `temporary_uploads/<upload_id>/` for the user's sessions

## Quarantine and rollback

Before deleting database rows, owned directories are atomically renamed to
sibling names containing `.deleting-<random>`. If the database transaction or
audit insert fails, the rename is reversed and the account remains intact. After
a successful commit the quarantined objects are purged.

If purge fails, the API still reports `success=true` but sets
`cleanup_complete=false` and a non-zero `cleanup_failures`; a best-effort
`admin_user_delete_cleanup_failed` audit row is written. The original paths have
already been moved, so an operator must remove the remaining `.deleting-*`
directories manually.

## Boundaries

This is an application-level delete. It does not erase host backups, database
snapshots, filesystem snapshots, logs, or copies held outside CloudVault. It
also does not provide a graceful "transfer ownership before delete" flow; an
administrator must export or reassign data first if that is required.
