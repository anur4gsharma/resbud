# Git Integration and Release Report (`docs/59-git-integration-and-release-report.md`)

## 1. Commit & Branch Summary

- **Original `origin/main` commit**: `69e2326` (`docs(release): add generation/persistence fix log, acceptance report, and APK checksum`)
- **Final `main` / `origin/main` commit**: `6987a94` (`Merge pull request #8 from anur4gsharma/release/resbud-final-integration`)
- **Integration branch**: `release/resbud-final-integration` (tip `6f1bc18`, `git diff origin/main release/resbud-final-integration` is empty)
- **GitHub Pull Request**: [#8](https://github.com/anur4gsharma/resbud/pull/8) — merged into `main` after all required CI checks passed

## 2. Branch Audit & Disposition

- **Branches merged (in dependency order)**:
  1. `fix/final-product-reliability` (`79df92d`) — manuscript sanitizer, provenance checks, and centralized validation gate (27 files)
  2. `origin/feat/ieeetran-and-scientific-figure-system` (`bababc2`) — IEEEtran two-column format, `ieeetran_pdf.py`, `docx_footnotes.py`, scientific figure management system, and mobile/contract updates (48 files)
- **Branches selectively cherry-picked**: None (clean merges without conflicts)
- **Branches already integrated in `origin/main` (`69e2326`)**:
  - `feat/ieee-conference-format` (`f5342c1`, PR #4)
  - `fix/native-word-equations` (`64670b9`, PR #1, #3)
  - `feat/semantic-figure-placement` (`6acc7c6`, PR #4, #5)
  - `origin/fix/generation-response-contract` (`061fbbb`, PR #6)
  - `feat/mobile-product-redesign` (`1bf0452`, PR #7)
- **Branches superseded**: None
- **Branches left untouched**: All existing local and remote feature/fix branches were preserved intact (not deleted).

## 3. Conflicts & Integration Fixes Applied

- **Merge conflicts**: None. Both `79df92d` and `bababc2` applied cleanly onto `origin/main` (`69e2326`).
- **CI / Integration fixes committed on `release/resbud-final-integration`**:
  1. `a1a926d` — Formatted 26 integrated backend source/test files with `uv run ruff format src tests`.
  2. `638ceef` — Guarded `test_defective_pdf_fixture_leaks_are_removed_by_shared_sanitizer` in `backend/tests/test_manuscript_validation_gate.py` with `pytest.skip(...)` when the gitignored `format_specifier_papers/resbud-sarkarsetu.pdf` fixture is absent on CI (runs normally locally).
  3. `6f1bc18` — Updated `.github/workflows/ci.yml` to run `flutter test -j 1` to eliminate GitHub Actions runner contention timeouts.

## 4. Verification & Test Results

- **Backend (local, after final backend edit)**:
  - `uv run ruff format --check src tests`: `92 files already formatted` (exit 0)
  - `uv run ruff check src tests`: `All checks passed!` (exit 0)
  - `uv run mypy src`: `Success: no issues found in 58 source files` (exit 0)
  - `uv run pytest -q`: `304 passed, 1 warning in 33.08s` (exit 0)
- **Mobile / Flutter (local)**:
  - `flutter analyze`: `No issues found! (ran in 4.1s)` (exit 0)
  - `flutter test -r compact`: `328` passed (`All tests passed!`, exit 0)
- **GitHub Actions CI (PR #8, commit `6f1bc18`)**:
  - `CI/backend (push)`: Passed (`1m32s`)
  - `CI/mobile (push)`: Passed (`4m15s`)

## 5. Release Artifact (Android APK)

- **Built from**: `main` (`6987a94`)
- **Command**: `flutter build apk --release --dart-define=RESBUD_API_BASE_URL=https://resbud-api.onrender.com`
- **APK Path**: `releases/android/Resbud-release.apk` (`85.6MB` reported by Flutter build)
- **SHA-256**: `b7447c10ed9bee7d6d7db54f4fc3f45c5aec2ab3ab3056c5dd1d7ea150d1ecce` (recorded in `releases/android/checksums.txt`)
- **Signing Verification (`apksigner`)**:
  - Verified using APK Signature Scheme v2: `true`
  - Signer Certificate DN: `CN=Resbud Production, OU=Mobile Release, O=Resbud, C=US`
  - Certificate SHA-256: `36245f00aee995e828571a6f63bea5627e3cb3846adf5a4739a3cd6a8baa70f8`
- **Package & SDK Metadata (`aapt2`)**:
  - Package ID: `org.resbud.mobile`
  - Version: `0.1.0` (`versionCode='1'`)
  - `minSdkVersion`: `24`, `targetSdkVersion`: `36`
- **Production API URL**: `https://resbud-api.onrender.com` (`GET /health` returned `{"status":"alive"}`)

## 6. Deployment & Remaining Items

- **Render Backend Deployment**: Backend changes (`79df92d`, `bababc2`) were merged into `main` (`6987a94`). Render MCP requires interactive workspace selection before inspecting or triggering a deploy, so the exact deployed commit on Render was not directly verified/triggered in this session.
- **On-device APK installation & E2E smoke test**: The APK signature, package metadata, SHA-256, and production API health endpoint were verified; live emulator/device installation and interactive paper generation/export on the new APK were not run in this session.
