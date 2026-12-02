# Version History End-to-End Acceptance Tests & Release Report

## 1. Test Coverage Summary

### Acceptance Test Suite (`mobile/test/version_history_acceptance_test.dart`)
- **Acceptance 1–4 (Core 5-Version Sequence, Restart Persistence, Immutability, Exact Export)**:
  - Created a 5-version sequence for one project (`Urban Heat Risk Forecasting`):
    1. **V1**: Initial generation (`initialGeneration`)
    2. **V2**: Regenerated with additional research material (`sourceUpdatedGeneration`)
    3. **V3**: Regenerated after changing citation style to `apa_7` and template to `ieeetran_research_article` (`formatRegeneration`)
    4. **V4**: Regenerated after attaching two research figures (`Thermal Anomaly Map`, `Sensor Calibration Curve`)
    5. **V5**: Accepted section regeneration (`sectionRegeneration`)
  - Simulated application force-close and restart (`repo.close()` + `LocalProjectRepository.open(...)`), verified offline discovery in **My Papers**, and confirmed all 5 versions persisted intact.
  - Exported historical **V1**, **V3**, **V4**, and **V5** via `exportPaperVersionDocx` / `exportPaperVersionPdf` and verified exact title, template, page layout, authors, equations, figure captions, and references.
  - Verified **immutability**: editing V2 creates **V6** (`manualRevision`) without mutating V2; restoring V1 creates **V7** without deleting V2–V6.
- **Acceptance 5 (Responsive UI Overflow Verification)**:
  - Rendered `ManuscriptVersionsPage` at **320**, **360**, **375**, **390**, and **430** logical pixel widths with zero `RenderFlex` overflow exceptions.
- **Acceptance 6 (Failure Resilience)**:
  - Verified failed generation (`GenerationApiFailure`) creates no fake version.
  - Verified failed persistence / SQLite transaction interruption preserves all prior versions.
  - Verified corrupted historical snapshots and failed DOCX/PDF exports surface `SnackBar` error messages without crashing or mutating stored versions.

## 2. Full Regression Suite Results

### Backend (`backend/`)
- `uv run pytest -q`: **315 passed**, 1 warning in `22.01s`
- `uv run ruff check src tests`: **All checks passed!**
- `uv run mypy src`: **Success: no issues found in 58 source files**

### Flutter (`mobile/`)
- `flutter analyze`: **No issues found!** (`ran in 2.1s`)
- `flutter test -r compact`: **336/336 passed** (`0` failures)

## 3. Git Branch & Release APK Verification

- **Branch**: `feat/manuscript-version-history` (pushed to `origin/feat/manuscript-version-history`)
- **Implementation Commit SHA**: `81a7758` (`feat(versioning): implement manuscript version control, history UI, and acceptance tests`)
- **Signed Release APK**: `releases/android/Resbud-release.apk` (`85.8 MB`)
  - **Build Command**: `flutter build apk --release --dart-define=RESBUD_API_BASE_URL=https://resbud-api.onrender.com`
  - **Package ID**: `org.resbud.mobile`
  - **Version**: `0.1.0` (`versionCode=1`, `minSdk=24`, `targetSdk=36`)
  - **Production API URL Verified in `libapp.so`**: `https://resbud-api.onrender.com`
  - **Signature (`apksigner verify`)**: Verified (`APK Signature Scheme v2: true`, Signer #1: `CN=Resbud Production, OU=Mobile Release, O=Resbud, C=US`, cert SHA-256: `36245f00aee995e828571a6f63bea5627e3cb3846adf5a4739a3cd6a8baa70f8`)
  - **APK SHA-256**: `cb13f9ed43ac910987ccf12b3213776bfc0c35745fab301f2b209ec92a9d5a7a`

## 4. Emulator Installation & Smoke Test (`Medium_Phone_API_37.0` / `emulator-5554`)

- Installed `releases/android/Resbud-release.apk` via `adb install -r` (`Performing Streamed Install -> Success`).
- Launched `org.resbud.mobile` (`APP_PID=5954`), verified root layout hierarchy (`[0,0][1080,2400]`).
- Force-stopped (`am force-stop org.resbud.mobile`) and cold-relaunched (`RESTART_PID=6174`).
- Checked `adb logcat -d -s AndroidRuntime:E flutter:E`: `0` runtime/Flutter errors.
