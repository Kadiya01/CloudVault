# Stage 9.5 Phase 3: NFR2 Physical-Device Verification Report

Date: 2026-12-01  
Final NFR2 classification: **BLOCKED**  
NFR2 verified: **No**  
Application code changed: **No**  
Schema changed: **No**  
Existing evidence changed: **No**

## 1. Device availability

Physical-device detection was performed on the Windows host. No physical
Android or iOS device was connected or otherwise available to this test
environment.

| Device class | Required browser | Detected | Model / OS / browser | Classification |
|---|---|---|---|---|
| Android smartphone | Chrome | No | None | **BLOCKED** |
| iPhone or iPad | Safari | No | None | **BLOCKED** |

Supporting detection results:

- `adb` is not installed; `adb devices -l` could not be run.
- `idevice_id` and `xcrun` are not installed.
- No Android, iPhone, iPad, MTP, WPD or ADB device was identified by
  `Get-PnpDevice` or `Win32_PnPEntity`.
- The only present USB entries were hubs, USB controllers and two generic USB
  Composite Devices; no phone was identified.
- No device model, mobile OS version, Chrome version or Safari version can be
  recorded because no device was used.
- No emulation or desktop responsive emulation was substituted for physical
  testing.

## 2. Test environment

| Item | Result |
|---|---|
| Host | `DESKTOP-HCNFSPG` |
| Host OS | Microsoft Windows 10 Pro 10.0.19045 |
| Check time | 2026-12-01T21:07:08+01:00 |
| Existing CloudVault server | Not running at detection time |
| `http://127.0.0.1:5000/login` | Connection refused |
| Listening ports 5000/5014 | None found |
| Development entry point | `app.py` calls `app.run(debug=True)`, defaulting to localhost |
| Host LAN address | `192.168.43.65/24`, Wi-Fi |
| Public exposure attempted | No |
| Authentication/security weakened | No |

Because no physical devices were available, no LAN-accessible test server was
started and no network exposure was attempted. This avoids weakening the
existing localhost-only development setup without an approved deployment path.

## 3. Required workflows

No workflow was executed on a physical device.

| Workflow | Android Chrome | iOS Safari |
|---|---|---|
| Login and logout | NOT VERIFIED | NOT VERIFIED |
| Dashboard display and navigation | NOT VERIFIED | NOT VERIFIED |
| File upload | NOT VERIFIED | NOT VERIFIED |
| File download | NOT VERIFIED | NOT VERIFIED |
| Folder navigation | NOT VERIFIED | NOT VERIFIED |
| Recycle bin and restore | NOT VERIFIED | NOT VERIFIED |
| File sharing | NOT VERIFIED | NOT VERIFIED |
| Account/profile controls | NOT VERIFIED | NOT VERIFIED |
| Administrative screens, if applicable | NOT VERIFIED | NOT VERIFIED |

The isolated desktop/browser testing performed in earlier phases is not
physical-device evidence and is not generalized to either platform.

## 4. Usability inspection

No physical-device usability inspection was performed.

| Inspection item | Android Chrome | iOS Safari |
|---|---|---|
| Horizontal overflow | NOT VERIFIED | NOT VERIFIED |
| Text readability | NOT VERIFIED | NOT VERIFIED |
| Button and input usability | NOT VERIFIED | NOT VERIFIED |
| Touch-target accessibility | NOT VERIFIED | NOT VERIFIED |
| Navigation behaviour | NOT VERIFIED | NOT VERIFIED |
| Form validation | NOT VERIFIED | NOT VERIFIED |
| Upload progress visibility | NOT VERIFIED | NOT VERIFIED |
| Download behaviour | NOT VERIFIED | NOT VERIFIED |
| Dialog and confirmation usability | NOT VERIFIED | NOT VERIFIED |
| Layout/interaction failures | NOT VERIFIED | NOT VERIFIED |

## 5. Usability defects

No device-specific usability defects are recorded. Absence of a defect report
does not imply a pass: no physical device was available to expose defects.

## 6. Evidence

Directory: `stage9_5_evidence/phase3_nfr2/`

- `device_availability.json` — structured availability, environment, workflow
  and classification record.
- `device_detection.txt` — commands and observed detection results.
- No device screenshots were created because no physical device was used.

## 7. Limitations

- No Android smartphone with Chrome was available.
- No iPhone or iPad with Safari was available.
- The current development entry point binds to localhost by default; testing a
  physical phone over the LAN would require an approved, safe test deployment
  and network configuration.
- No mobile browser automation or emulator output is being treated as physical
  coverage.
- NFR2 cannot be generalized from desktop Chrome responsive checks.

## 8. Final classification

| Scope | Classification |
|---|---|
| Android physical Chrome | **BLOCKED** |
| iOS physical Safari | **BLOCKED** |
| NFR2 physical-device requirement | **BLOCKED / NOT VERIFIED** |
| NFR2 acceptance | **Not established** |

Phase 3 is complete as an availability and limitation assessment, but the
required physical-device workflows were not executed. Phase 4 (Linux
portability) has not been started. Awaiting owner approval and physical-device
availability before any further Phase 3 work.
