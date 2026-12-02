# Backup and retention

CloudVault has three distinct retention concepts.

## Versioned file backups

Every completed normal or resumable upload stores the accepted bytes in
`storage/<user_id>/<uuid>` and creates an initial `file_versions` row plus a copy
under `backup/<user_id>/<file_id>/`. Version restore first snapshots the current
bytes as a new version, then verifies and restores the requested backup.

At most **5 versions** are retained per file (`MAX_RETAINED_VERSIONS`). Older
rows are removed in the same transaction; their backup files are unlinked only
after the transaction commits. Restore verifies SHA-256 and size and records a
`backup_checks` outcome (`ok`, `damaged`, `missing`) without modifying the live
file when verification fails.

## Recycle bin

Soft deletion sets `files.status='deleted'` and `deleted_at`; bytes remain in
primary storage and count toward the quota. Deleted files can be restored within
**30 days** (`RETENTION_DAYS`). After expiry, restore returns an error and the
file becomes eligible for permanent deletion/purge. Permanent deletion removes
the file row, versions, shares and physical objects using quarantine/rollback
safety.

## Account deletion

Administrator permanent deletion removes the account's files, versions, shares,
folders, tags, upload sessions and owned storage/backup/temp directories
immediately, as described in `ACCOUNT_DELETION.md`.

## Operational guidance

- `backup/` protects against accidental file loss, not host/disk loss. Keep
  independent off-site copies of `instance/`, `storage/` and `backup/`.
- `flask --app app cleanup-uploads` cleans expired resumable-upload chunks.
- Recycle-bin purge is user-triggered or performed during permanent deletion; no
  background scheduler is bundled.
- Define an audit-log retention policy separately; the application appends to
  `activity_logs` and `login_attempts` without automatic pruning.
