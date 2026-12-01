# Resbud Final Campaign — Final Product Acceptance Report

**Report Date:** 2026-12-01  
**Branch / Verified Source Commit:** `fix/final-product-reliability` & `main` @ `ffe87c5de9a6df5783e2350aef7656d313d07203`  
**Production Backend:** `https://resbud-api.onrender.com` (Render Service `srv-dbt0425ckfvc73cd2s50`, Live Deploy `dep-dc74gkhsrm7s73cgn30g`)  
**Release Artifact:** `releases/android/Resbud-release.apk`  
**Prior Audit & Fix Docs:**  
- [docs/51-final-reliability-root-cause-audit.md](./51-final-reliability-root-cause-audit.md)  
- [docs/52-generation-and-persistence-fixes.md](./52-generation-and-persistence-fixes.md)

---

## 1. Executive Summary & Release Decision

**RELEASE DECISION: CONDITIONAL GO (Approved for Private Beta / Evaluator Release)**

Resbud's two critical blocking failures—production `HTTP 500` crashes on paper analysis/generation (e.g., Support Request ID `15081d9f-e4e2-43fa-8cfc-6867b478a3bb`) and unreliable local manuscript/figure persistence—have been diagnosed, fixed, regression-tested, deployed to Render production (`dep-dc74gkhsrm7s73cgn30g`), and verified end-to-end inside a signed release APK (`Resbud-release.apk`) running on Android emulator against live `https://resbud-api.onrender.com` and Gemini.

**Why "CONDITIONAL GO" rather than unconditional Public Store GA:**
1. **Emulator vs. Physical Device:** End-to-end signed-APK verification was executed on Android Emulator (`emulator-5554`, `Medium_Phone_API_37.0`, Android 16 / `sdk_gphone64_x86_64`), as no physical Android hardware handset was attached over USB during release qualification.
2. **Multi-Image Live Payload Ceiling on Free-Tier Render:** `render.yaml` updates `RESBUD_MAX_REQUEST_BODY_BYTES` to `"10485760"` (10 MiB), which applies on Render Blueprint sync; on manually managed Render services where Blueprint sync has not been triggered, large unresized multi-image base64 uploads above 4 MiB still require Blueprint/dashboard environment sync or smaller attached image sizes.
3. **Production QA JWT Authentication:** The mobile client requires a valid production JWT saved in Connection Settings (`Test Connection` verified `Status: Ready`) to authenticate requests against `https://resbud-api.onrender.com` unless end-user sign-in is provisioned for that deployment.

---

## 2. Production Failure Investigation (`15081d9f-e4e2-43fa-8cfc-6867b478a3bb`)

Render production logs localized the reported Android incident (`15081d9f-e4e2-43fa-8cfc-6867b478a3bb`) to an unhandled `HTTP 500 Internal Server Error` inside `POST /api/v1/generations`, preceded by `POST /api/v1/analyze` (`fe51f3f2-6f02-4243-abff-be1f791879f0`, `HTTP 500`) whose error Flutter silently swallowed. Root causes were confirmed to be:
- Blind error logging in `SafeUnexpectedErrorMiddleware` (`safe_errors.py`) hiding validation trace context.
- Deterministic post-LLM and heuristic Pydantic bounds overflows (`ReferenceInput` fields on real `.docx`/`.pdf` text, `ManuscriptPlan.abstract > 4000`, `PaperDraft.keywords > 100`, `ReviewWarning.message > 1000`, >100 warnings, and `ZeroDivisionError` on non-body section selections).
- Secondary client/backend contract mismatches (`include_review_notes_appendix` causing `422` on export; `partially_complete` vs `partial` status check; SQLite schema column drift in `project_figures` and non-transactional post-generation UI flows).

All identified issues are fixed and live in deploy `dep-dc74gkhsrm7s73cgn30g` (`ffe87c5de9a6df5783e2350aef7656d313d07203`, `status: "live"`, finished `2026-12-01T04:09:42.974845Z`).

---

## 3. Automated Test & Static Analysis Verification (`ffe87c5`)

| Suite / Tool | Command | Result | Scope & Notes |
|---|---|---|---|
| **Backend Tests** | `cd backend && uv run pytest -q` | **280 passed**, 1 warning (`21.25s`) | Includes new `tests/test_final_reliability_regression.py` covering real docs (`ASEP 2 RP.docx`, `resbud.pdf`), boundary overflows, middleware sanitization, error classification, and export contracts. |
| **Backend Linter** | `cd backend && uv run ruff check src tests` | **All checks passed!** | Zero lint issues across `src` and `tests`. |
| **Backend Type Check** | `cd backend && uv run mypy src` | **Success: no issues found in 52 source files** | Full strict type check across backend package. |
| **Flutter Static Analysis** | `cd mobile && flutter analyze` | **No issues found!** (`2.5s`) | Zero analyzer errors, warnings, or infos. |
| **Flutter Unit / Widget / SQLite Tests** | `cd mobile && flutter test -r compact -j 2` | **324 passed** (`01:52`) | Includes `test/final_reliability_regression_test.dart` covering SQLite schema v4 migration, immediate post-generation persistence, save-race revision guard, figure byte rehydration, historical version open/restore badges, and state semantics. |

---

## 4. Production Backend & Real Gemini Scenario Matrix

### 4.1 Direct Live API Probes (`https://resbud-api.onrender.com`, commit `ffe87c5`)
- `GET /health/live` → `HTTP 200` (`{"status": "alive"}`)
- `GET /health/ready` → `HTTP 200` (`{"status": "ready"}`)
- `POST /api/v1/analyze` (`ASEP 2 RP.docx`) → `HTTP 200` (`request_id: 98c8703b-3170-48b9-9dab-075f1a8419b2`)
- `POST /api/v1/generations` (IEEE + boundary stress + figure) → `HTTP 200` (`request_id: 4cb4b733-447a-4011-8b69-e2ebc7022d57`, `gemini-3.1-flash-lite`, `duration_ms: 20373`, `1278` words, `completion_status: "completed"`)
- `POST /api/v1/generations/sections` → `HTTP 200` (`request_id: 53845328-2d0c-416a-b95d-fa45c97652fd`, section length `1852`)
- `POST /api/v1/exports/docx?include_review_notes_appendix=true` → `HTTP 200` (`43770` bytes, `media=['word/media/image1.jpg']`, `has_oMath=True`)
- `POST /api/v1/exports/pdf?include_review_notes_appendix=false` → `HTTP 200` (`25529` bytes, valid PDF)

### 4.2 Four Real Gemini Generation & Export Scenarios (Live Production `resbud-api.onrender.com`)

| Scenario | Format & Input Type | HTTP Status & Model | Generated Words & Diagnostics | Export Artifacts Verified |
|---|---|---|---|---|
| **A (`A_manual_ieee`)** | IEEE Conference, manual project inputs | `200`, `gemini-3.1-flash-lite` | `938` words, `needs_input: ['methodology', 'results']`, `8` warnings | DOCX `41008 B`, PDF `10687 B` |
| **B (`B_txt_standard`)** | Standard Academic, `.txt` research notes | `200`, `gemini-3.1-flash-lite` | `778` words, `needs_input: ['methodology']`, `2` warnings | DOCX `40035 B`, PDF `17733 B` |
| **C (`C_mixed_twocol`)** | Two-Column Academic, extracted text from `ASEP 2 RP.docx` + `resbud.pdf` | `200`, `gemini-3.1-flash-lite` | `823` words, `needs_input: ['methodology', 'discussion']`, `6` warnings | DOCX `41133 B`, PDF `24870 B` |
| **D (`D_three_figs_ieee`)** | IEEE Conference, 3 attached PNG figures (`System Architecture Overview`, `Latency Distribution Curve`, `Android Release Persistence Screen`) + math formula | `200`, `gemini-3.1-flash-lite` | `964` words, `needs_input: []`, `5` warnings | DOCX `43350 B` (`media=3`), PDF `25665 B` (rendered pages visually inspected via LibreOffice + `pdftoppm`: two-column IEEE typography, equation `(1)`, comparison table, and all 3 embedded figures verified clean without overlap or broken boxes) |

---

## 5. Signed Android Release APK Verification & Live Emulator E2E

### 5.1 APK Artifact & Cryptographic Verification
- **File Path:** `releases/android/Resbud-release.apk`
- **File Size:** `85,145,347` bytes (`85.1 MB` Flutter release build output)
- **SHA-256 Checksum (`releases/android/checksums.txt`):**  
  `acb56a215253fcedfe4d913d90f737c720f395afbf49f4361d717b8b3ed91b39  Resbud-release.apk`
- **Build Command:** `flutter build apk --release --dart-define=RESBUD_API_BASE_URL=https://resbud-api.onrender.com`
- **App Metadata (`aapt2 dump badging`):**
  - Package: `org.resbud.mobile`
  - Version: `versionName='0.1.0'`, `versionCode='1'`
  - SDKs: `minSdkVersion='24'`, `targetSdkVersion='36'`, `compileSdkVersion='36'`
- **Signature Verification (`apksigner verify --verbose --print-certs`):**
  - Result: **`Verifies`** (`APK Signature Scheme v2: true`)
  - Signer Certificate DN: `CN=Resbud Production, OU=Mobile Release, O=Resbud, C=US`
  - Certificate SHA-256 Digest: `36245f00aee995e828571a6f63bea5627e3cb3846adf5a4739a3cd6a8baa70f8` (`RSA 2048`)
- **Binary Hygiene (`libapp.so` string scan):** Confirmed `https://resbud-api.onrender.com` compiled in; zero occurrences of `10.0.2.2:8000`, `127.0.0.1:8000`, or embedded `AIzaSy` keys.

### 5.2 Live Signed-APK End-to-End Verification on Android Emulator (`emulator-5554`)
Executed cleanly against live `https://resbud-api.onrender.com` with `org.resbud.mobile` installed from `releases/android/Resbud-release.apk` on `Medium_Phone_API_37.0` (`sdk_gphone64_x86_64`):
1. **Accurate Auth Failure Classification:** Before saving JWT, tapping Generate cleanly surfaced `HTTP 401` guidance and real `Support request ID: 9b887c51-9cc0-4d22-9d9b-fdb4f5cfe350` (not masked behind a fake error or crash).
2. **Production Connectivity:** Saved QA JWT -> `Test Connection` reported `Connected to production backend (https://resbud-api.onrender.com) / Status: Ready`.
3. **Real Gemini Generation & Immediate Persistence Across Force-Stop:** Generated a real 6-section manuscript (`4398 / 5000 words`), tapped `"Keep editing"` (previously destructive), terminated process via `adb shell am force-stop org.resbud.mobile`, relaunched -> generated manuscript appeared intact in `My Papers`.
4. **Edit Versioning & Second Force-Stop Survival:** Reopened paper, appended `VERIFIED_E2E_EDIT_V2` to Abstract, saved (`Paper draft / v3 · Manual Edit / Saved`), executed second `adb shell am force-stop org.resbud.mobile`, relaunched -> `My Papers` listed `v3 Saved`, and reopened editor contained `VERIFIED_E2E_EDIT_V2`.
5. **In-App DOCX & PDF Export + Visual Inspection:** Tapped DOCX & PDF export inside the running APK (`Exported DOCX: .../Download/resbud-...docx` `48,987 B`; `Exported PDF: .../Download/resbud-...pdf` `49,734 B`). Both pulled artifacts rendered 9 pages via LibreOffice + `pdftoppm` and passed visual inspection.

---

## 6. Known Operational Notes & Recommendations

1. **Physical Handset Smoke Check:** Before broader distribution beyond evaluator/private-beta channels, run one smoke cycle (create project -> attach 2 images -> generate -> force-close -> reopen -> export DOCX/PDF) on a physical Android device to complement the emulator E2E suite.
2. **Render Blueprint Environment Sync:** Trigger Blueprint sync on Render (`srv-dbt0425ckfvc73cd2s50`) if large >4 MiB raw multi-figure uploads are expected directly via `/api/v1/generations` so `RESBUD_MAX_REQUEST_BODY_BYTES=10485760` takes effect in live service environment variables.
3. **Observability Follow-up:** With `SafeUnexpectedErrorMiddleware` sanitized diagnostics now deployed, periodic Render error-log reviews will surface exact `exc_type`, traceback leaf frame, and Pydantic `detail_locs` cleanly without exposing user content.
