# Deployment

CloudVault is a Flask + SQLite application. It stores the database in
`instance/cloudvault.db`, live bytes in `storage/`, version backups in `backup/`
and incomplete chunks in `temporary_uploads/`. All four locations must be on
persistent storage and writable by the service account.

## Requirements

- Python 3.14 (developed against 3.14.10)
- The declared dependencies: `pip install -r requirements.txt`

## Configuration

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `CLOUDVAULT_SECRET_KEY` | Yes | none | Session/CSRF signing; startup fails if absent |
| `CLOUDVAULT_COOKIE_SECURE` | Production HTTPS | off | Set `1` behind HTTPS |
| `CLOUDVAULT_MAX_UPLOAD_BYTES` | No | 1 GiB | Flask request-size limit |
| `CLOUDVAULT_ALLOWED_EXTENSIONS` | No | documented allow-list | Comma-separated upload extensions |
| `CLOUDVAULT_DEFAULT_QUOTA_BYTES` | No | 100 MiB | Quota for new/default accounts |

Generate a secret with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

## Windows

```powershell
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:CLOUDVAULT_SECRET_KEY = "replace-with-a-long-random-value"
flask --app app init-db
flask --app app create-admin
python app.py
```

## Linux/macOS

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
export CLOUDVAULT_SECRET_KEY="replace-with-a-long-random-value"
flask --app app init-db
flask --app app create-admin
python app.py
```

`python app.py` is the development entry point. For production, run the Flask
application behind a production WSGI server and HTTPS reverse proxy; a WSGI
server is not bundled in `requirements.txt`. The app enables secure cookies only
when `CLOUDVAULT_COOKIE_SECURE=1`.

## Operations

- `flask --app app cleanup-uploads` removes expired temporary chunks and marks
  stale sessions `aborted`; it is idempotent and never touches permanent files.
- Back up the whole `instance/`, `storage/`, `backup/` and
  `temporary_uploads/` set for a consistent restore. `backup/` alone is not a
  disaster-recovery copy because it is on the same host.
- Run one SQLite writer process at a time or accept SQLite's single-writer
  locking. The application uses `BEGIN IMMEDIATE` for quota, admin and deletion
  critical sections.

## Verification status

Tested environment: Windows 10 Pro `10.0.19045` / Python 3.14.10: full suite
passed (`215 passed, 1 skipped`, 2026-12-02). This records the environment
actually tested; it is not a minimum Windows version requirement. Windows and
Linux are the intended portability targets, but Linux support has not been
verified.

Linux: **not executed and not verified**. On 2026-12-01 this machine reported no
WSL distribution (`wsl.exe -l -v` exited with usage/error output) and no Docker
runtime was available. The project owner deferred NFR5 verification on
2026-12-02; it remains **BLOCKED / NOT VERIFIED** and is not waived. Run the
following on a Linux host to close NFR5:

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python -m pytest -q
python -m compileall app tests
```

Then record the interpreter/platform and exact pytest summary in the
requirements traceability matrix.
