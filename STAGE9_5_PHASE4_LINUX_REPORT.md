# Stage 9.5 Phase 4 - Linux Portability (NFR5)

Date: 2026-12-01

## Status

**BLOCKED / NOT VERIFIED**

NFR5 is: "Portability: runs on Windows and Linux."

No genuine Linux environment was available on the verification host. No Linux
installation, command, test, or application workflow was executed. Windows-only
execution is not evidence for NFR5.

## Environment availability

Host: Microsoft Windows 10 Pro, version `10.0.19045`.

`wsl.exe` exists at `C:\WINDOWS\system32\wsl.exe`, but no installed WSL
distribution is available:

| Check | Result |
|---|---|
| `wsl.exe --version` | Exit `1`; no version information |
| `wsl.exe --status` | Exit `50`; no status details |
| `wsl.exe -l -v` | Exit `1`; usage/help instead of installed distributions |
| `wsl.exe -l -q` | Exit `1`; usage/help instead of installed distributions |
| `wsl.exe --list --online` | Exit `0`; installable distributions only, not installed distributions |
| `HKCU\Software\Microsoft\Windows\CurrentVersion\Lxss` | Not present |
| `Get-VM` / Hyper-V services `vmms`, `vmcompute` | Not available |
| VirtualBox | Not present |
| VMware Workstation | Not present |
| Docker | Not present |
| Podman | Not present |

No Linux distribution, Linux VM, or container runtime was available. Installing
WSL, a distribution, a VM, or another runtime would be a system change and was
not performed.

The repository documentation says Windows 11, while this host reports Windows 10
Pro `10.0.19045`. This does not affect the blocker: only Windows was available.

## Static portability inspection

The Phase 4 Step 2 inspection covered deployment documentation, dependencies,
configuration, path handling, persistence, and test assumptions. Details are in
`stage9_5_evidence/phase4_linux/portability_inspection.md`.

Summary:

- `docs/DEPLOYMENT.md` includes Linux/macOS setup commands and already records
  that Linux execution is pending.
- `requirements.txt` declares only Flask and pytest.
- Application paths use `pathlib`; no hardcoded Windows drive letters or path
  separators were found in application code.
- Database, storage, backup, temporary-upload, and session settings are
  environment-driven.
- `os.replace`, `unlink`, and `shutil` are cross-platform APIs, but their Linux
  behavior was not executed.
- Linux file permissions, case-sensitive filesystem behavior, SQLite locking,
  atomic replacement, and symbolic-link behavior remain unverified.
- The full test suite was not run on Linux.

Static inspection found no obvious Linux-only blocker. That is not a pass; it
only identifies what must be verified on a real Linux host.

## Linux checks not executed

- Create a Python 3.14 virtual environment and install dependencies.
- Run `python -m compileall app tests`.
- Run the full test suite with `python -m pytest -q`.
- Initialize the database with `flask --app app init-db`.
- Create an administrator and start the application.
- Verify registration, login/logout, CSRF, and session behavior.
- Verify file/folder operations, upload/download, quota, tags, and search.
- Verify resumable uploads, resume, cleanup, and expiry handling.
- Verify versioned backups, restore, and checksum validation.
- Verify recycle-bin restore, permanent deletion, and share links.
- Verify administrator actions, account deletion, and audit logging.
- Verify storage, backup, temporary-upload, and database persistence across
  restart.

## Classification

| Item | Result |
|---|---|
| NFR5 | **BLOCKED / NOT VERIFIED** |
| Phase 4 | **BLOCKED** |
| Linux pass claimed | No |
| Application code changed | No |
| Schema/dependencies changed | No |
| System infrastructure installed | No |

The requirements traceability matrix currently records NFR5 as "In progress".
This phase does not change that status to Verified.

## Evidence

- `stage9_5_evidence/phase4_linux/linux_availability.json`
- `stage9_5_evidence/phase4_linux/portability_inspection.md`
- Existing Linux instructions: `docs/DEPLOYMENT.md`
- Existing pending status: `REQUIREMENTS_TRACEABILITY_MATRIX.md` (NFR5)

## What would close NFR5

Run the documented Linux commands on a genuine Linux host and record:

- Linux distribution and kernel version.
- Python version.
- Exact command outputs.
- Full pytest summary, including any skips.
- `compileall` result.
- Startup and core workflow results.
- Any Linux-specific failures or deviations.

Phase 5 has not been started. Further work requires owner authorization and,
for NFR5, a genuine Linux environment.
