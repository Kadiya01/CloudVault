# CloudVault API

All JSON endpoints require a signed-in session unless marked public. Mutating
JSON/raw requests require the `X-CSRF-Token` header; ordinary HTML forms use the
`csrf_token` field. Authentication failures on JSON routes return `401`,
authorization failures return `403`, missing/invalid CSRF returns `400`, and
unknown or foreign owned records return `404`.

Unexpected database/server failures under `/api/` return a generic JSON body:

```json
{"error": "A database error occurred. Please try again."}
```

Internal SQL, filesystem paths and tracebacks are never returned. HTML routes
keep the rendered `error.html` page.

## Authentication

| Method | Path | Notes |
|---|---|---|
| `GET, POST` | `/register` | Public; always creates a `user` account |
| `GET, POST` | `/login` | Public; username or email |
| `POST` | `/logout` | Signed-in user; CSRF token required |

## Files and folders

| Method | Path | Notes |
|---|---|---|
| `GET` | `/files` | Owner file listing |
| `GET` | `/folders/<id>` | Owner folder listing |
| `POST` | `/folders` | Create folder |
| `POST` | `/folders/<id>/rename` | Rename folder |
| `POST` | `/folders/<id>/move` | Move folder |
| `POST` | `/files/upload` | Multipart upload; quota checked under `BEGIN IMMEDIATE` |
| `GET` | `/files/<id>` | File detail |
| `GET` | `/files/<id>/download` | Verified download (SHA-256 + size) |
| `POST` | `/files/<id>/rename` | Rename file |
| `POST` | `/files/<id>/move` | Move file |
| `POST` | `/files/<id>/delete` | Soft delete to recycle bin |
| `POST` | `/tags` | Create tag |
| `POST` | `/files/<id>/tags` | Assign tag |
| `POST` | `/files/<id>/tags/<tag_id>/delete` | Remove tag |

## Versions and backups

| Method | Path | Notes |
|---|---|---|
| `GET` | `/api/files/<id>/versions` | Owner version history (JSON) |
| `POST` | `/api/files/<id>/versions/<version_id>/restore` | Verified restore (JSON + CSRF) |

Each upload creates an initial backup version. At most five versions are
retained per file. Restore verifies the backup checksum first.

## Recycle bin

| Method | Path | Notes |
|---|---|---|
| `GET` | `/recycle-bin` | Recycle-bin page |
| `GET` | `/api/recycle-bin` | Deleted files, expiry and `retention_days` |
| `POST` | `/api/recycle-bin/files/<id>/restore` | Restore within 30 days |
| `POST` | `/api/recycle-bin/files/<id>/delete` | Permanently delete one file |
| `POST` | `/api/recycle-bin/purge` | Permanently delete expired files |

## Shares

| Method | Path | Notes |
|---|---|---|
| `GET` | `/shares` | Share management page |
| `GET` | `/api/files/active` | Files eligible for sharing |
| `GET, POST` | `/api/shares` | List/create shares (POST requires CSRF) |
| `POST` | `/api/shares/<id>/revoke` | Revoke owned share |
| `GET` | `/api/s/<token>` | Public metadata; no token is logged |
| `GET` | `/s/<token>` | Public share page |
| `GET` | `/s/<token>/download` | Public download; verified before serving |

Public download rejects missing, tampered or unverifiable stored bytes with
`404`.

## Resumable uploads

| Method | Path | Notes |
|---|---|---|
| `POST` | `/api/uploads/start` | Start session (JSON + CSRF) |
| `PUT` | `/api/uploads/<id>/chunk/<n>` | Upload raw chunk (CSRF header) |
| `GET` | `/api/uploads/<id>/status` | Received/missing chunks |
| `POST` | `/api/uploads/<id>/complete` | Verify, assemble, quota-check, commit |

Chunk size is 2 MB. Sessions expire 24 hours after creation.

## Administration

| Method | Path | Notes |
|---|---|---|
| `GET` | `/admin` | Admin dashboard page |
| `GET` | `/admin/users` | User directory page |
| `GET` | `/admin/users/<id>` | User detail page |
| `GET` | `/api/admin/overview` | Metrics |
| `GET` | `/api/admin/users` | Paginated/searchable directory |
| `GET` | `/api/admin/users/<id>` | User detail |
| `POST` | `/api/admin/users` | Create user |
| `PATCH` | `/api/admin/users/<id>` | Status, role and/or quota |
| `DELETE` | `/api/admin/users/<id>` | Permanent deletion |

`PATCH` accepts `is_active`, `role` (`user`/`admin`) and `quota_bytes`
(non-negative integer; `0` means the configured default). Self-disable,
self-demotion and removing the last active administrator are rejected.

`DELETE` rejects self-deletion and deleting the last active administrator with
`409`. On success it returns:

```json
{
  "success": true,
  "message": "User account deleted.",
  "deleted_user": {"id": 4, "username": "alice", "email": "a@example.test"},
  "summary": {"files": 3, "file_versions": 3, "folders": 1, "tags": 0,
              "shares": 1, "upload_sessions": 0, "used_bytes": 42},
  "cleanup_complete": true,
  "cleanup_failures": 0
}
```

`cleanup_complete=false` means the database delete committed but one or more
quarantined physical objects could not be purged; operators must clean those
manually. See `ACCOUNT_DELETION.md`.
