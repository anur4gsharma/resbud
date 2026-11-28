# 46 — Real-World Product Testing & Multi-Paper Generation Plan

**Campaign Date:** November 28, 2026  
**Roles:** Principal QA Engineer, AI Product Evaluator, Academic Publishing Specialist, Flutter Test Engineer, Backend Reliability Engineer  
**Target Production Backend:** `https://resbud-api.onrender.com`  
**Target Mobile Device:** Android 17 Emulator (`emulator-5554`, `Medium_Phone_API_37.0`, `sdk_gphone64_x86_64`)  
**Repository Baseline Commit:** `d504ca2`

---

## 1. Phase 1 — Application & Environment Audit

### 1.1 Entry Points & Configuration
* **Flutter Mobile Entry Point:** [`mobile/lib/main.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/main.dart) (`main()` -> `ResbudBootstrap` -> `ResbudApp` -> `ProjectListPage`).
* **Backend Entry Point:** [`backend/src/resbud_api/main.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/main.py) (`create_app()` FastAPI factory).
* **API Client Configuration:**
  * [`mobile/lib/features/generation/generation_api_client.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/generation/generation_api_client.dart) (`GenerationApiClient.defaultBaseUrl`)
  * [`mobile/lib/features/export/docx_export_client.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/export/docx_export_client.dart) (`DocxExportApiClient`)
  * Release builds default to `https://resbud-api.onrender.com`; debug builds can target `RESBUD_API_BASE_URL` via `--dart-define`.
* **Authentication Flow:**
  * Backend [`backend/src/resbud_api/core/auth.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/core/auth.py) enforces HS256 JWT Bearer tokens in production (`iss: https://resbud-api.onrender.com/auth`, `aud: resbud-production`).
  * Mobile [`mobile/lib/data/auth_session_manager.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/data/auth_session_manager.dart) and [`mobile/lib/features/auth/auth_session_dialog.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/auth/auth_session_dialog.dart) persist the JWT token in SQLite (`app_settings.session_bearer_token`) and support `RESBUD_AUTH_TOKEN` via `--dart-define`.
* **Android Release Configuration:**
  * [`mobile/android/app/build.gradle.kts`](file:///home/anur4gsharma/college/CP/FODS/mobile/android/app/build.gradle.kts): `applicationId = "org.resbud.mobile"`, JVM 17 target, release signing via `key.properties` when present.
  * Existing release APK at [`releases/android/Resbud-release.apk`](file:///home/anur4gsharma/college/CP/FODS/releases/android/Resbud-release.apk).

### 1.2 Core Subsystems Audited
| Subsystem | Implementation Files | Audit Observations |
|---|---|---|
| **Input Modes & Import** | [`project_input_page.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/project_input/project_input_page.dart), [`source_document_importer.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/import/source_document_importer.dart), [`document_project_extractor.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/import/document_project_extractor.dart) | Supports Document Mode & Structured Brief Mode. Client-side parsing for `.txt`, `.md`, `.docx`, `.pdf` (unencrypted FlateDecode streams), and images (`.png`, `.jpg`, `.webp`, `.gif`, `.bmp`). Backend `/api/v1/documents/extract` (multipart) and `/api/v1/analyze`. |
| **Format & Citations** | [`generation_models.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/generation/generation_models.dart), [`models.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/domain/models.py) | Page layouts: `single_column`, `two_column_academic`. Templates: `default`, `ieee_conference`. Citation styles: `ieee`, `apa_7`, `user_supplied`, `other`. |
| **Authors & Affiliations** | [`resbud_author_card.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/shared/widgets/resbud_author_card.dart), [`author_affiliation_validator.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/project_input/author_affiliation_validator.dart), [`ieee_conference.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/templates/ieee_conference.py) | Dynamic $N$ authors and $M$ affiliations with reordering, corresponding-author flag, and IEEE grid layout. |
| **Figures & Placement** | [`project_figure.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/data/project_figure.dart), [`project_image_storage.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/data/project_image_storage.dart), [`figure_manager_sheet.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/paper_editor/figure_manager_sheet.dart), [`figure_analyzer.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/figure_analyzer.py), [`figure_planner.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/figure_planner.py), [`figure_distributor.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/figure_distributor.py) | Local disk + SQLite blob fallback for binary images; semantic placement (`column_width` vs `full_width`, section assignment, sequential reindexing). |
| **Generation Pipeline** | [`generation.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/generation.py), [`long_form_engine.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/long_form_engine.py), [`manuscript_planner.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/manuscript_planner.py), [`section_generator.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/section_generator.py), [`gemini_provider.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/providers/gemini_provider.py) | Planned multi-section generation with adaptive word budgets, depth validation, bounded continuation, integrity checks, and reference/equation processing. |
| **Native OMML Equations** | [`math_omml.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/math_omml.py), [`equation_engine.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/equation_engine.py), [`omml_parser.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/docx_viewer/omml_parser.dart) | LaTeX -> MathML -> native Word `<m:oMath>` / `<m:oMathPara>` XML via `latex2mathml` + `mathml2omml-as`. Flutter viewer renders via `flutter_math_fork`. |
| **SQLite & Saved Library** | [`local_project_repository.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/data/local_project_repository.dart), [`main.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/main.dart) | Schema v3 (`projects`, `paper_versions`, `project_figures`, `project_image_blobs`, `app_settings`, `database_meta`). Dashboard, My Papers, Projects tabs. |
| **Editor, Viewers & Export** | [`paper_editor_page.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/paper_editor/paper_editor_page.dart), [`docx_viewer.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/docx_viewer/docx_viewer.dart), [`pdf_viewer.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/pdf_viewer/pdf_viewer.dart), [`docx_export.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/docx_export.py), [`pdf_export.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/pdf_export.py) | 3-mode workspace (DOCX canvas, PDFium `pdfrx` viewer, 3-pane Editor). MediaStore `Downloads` saver on Android. |

### 1.3 Live Environment & Baseline Check Results
* **Deployed Backend (`https://resbud-api.onrender.com`):**
  * `GET /health/live` -> `HTTP 200 {"status":"alive"}`
  * `GET /health/ready` -> `HTTP 200 {"status":"ready"}`
  * `POST /api/v1/generations` (unauthenticated) -> `HTTP 401 UNAUTHENTICATED`
  * `POST /api/v1/documents/extract` (multipart with valid signed test JWT) -> `HTTP 200`
* **Android Emulator:** `Medium_Phone_API_37.0` (`emulator-5554`, `sdk_gphone64_x86_64`) booted; `org.resbud.mobile` installed.
* **Host Inspection Tooling:** LibreOffice (`soffice`), `pdftoppm`, Ghostscript (`gs`), Python `uv`, Flutter SDK available.
* **Baseline Automated Suites (pre-campaign):**
  * Backend: `uv run ruff check src tests` (clean), `uv run mypy src` (52 files clean), `uv run pytest -q` (263 passed).
  * Mobile: `flutter analyze` (0 issues), `flutter test` (315 passed).
* **Sample Research Assets Found:**
  * [`test_assets/`](file:///home/anur4gsharma/college/CP/FODS/test_assets): `research_notes.txt`, `architecture_diagram.png`, `convergence_curves.png`, `benchmark_comparison.png`, `generated_paper.json/.docx/.pdf`.
  * [`format_specifier_papers/`](file:///home/anur4gsharma/college/CP/FODS/format_specifier_papers): `01_complete_research_brief.txt`, `02_partial_research_brief.txt`, `03_incoherent_research_notes.txt`, `ASEP 2 RP.docx`, `Training Foundation Models with a Single Algorithm.pdf`, `resbud-sarkarsetu.pdf`, dossiers.

---

## 2. Campaign Test Matrix (Phases 2–14)

| Phase | Scope | Execution Method | Output / Evidence |
|---|---|---|---|
| **Phase 2** | 8 diverse research fixtures across CV/AI, IR/RAG, SE, ML, Distributed Systems, Incomplete Edge Vision, Image-First Multimodal, Complex Mixed-Input | Create deterministic JSON/TXT/DOCX/PDF/PNG/JPG/WebP assets in `test_assets/campaign_fixtures/` | Verified source bundles + synthetic-label compliance |
| **Phase 3** | All 6 input paths (Manual Form, TXT, DOCX, PDF, Image-First, Mixed Input) | Exercise Flutter `SourceDocumentImporter`, `DocumentProjectExtractor`, backend `/extract` & `/analyze`, and live Android UI | Input Workflow Results Matrix |
| **Phase 4** | Live generation of all 8 papers on `https://resbud-api.onrender.com` (sequentially, bounded concurrency) | Real `POST /api/v1/generations` calls; cover single-column, two-column academic, IEEE conference; length presets 1200/2500/4000/6000 | Raw response JSONs, timings, token/word metrics in `test_assets/campaign_outputs/` |
| **Phase 5** | Academic quality, structural completeness, citations, and research integrity audit | Deterministic audit script + manual editorial review of all 8 manuscripts | `docs/48-manuscript-quality-evaluation.md` |
| **Phase 6** | Contextual figure placement, captioning, numbering, column vs full-width span, aspect ratio | Inspect exported DOCX XML + rendered PDF pages via `pdftoppm` + `read_file` visual check | Visual verification notes & rendered page PNGs |
| **Phase 7** | Native Word OMML equations (inline, display, fractions, sums, integrals, matrices, aligned, probability) | Inspect `word/document.xml` for `<m:oMath>` / `<m:oMathPara>`, verify LibreOffice/PDF rendering & Flutter `OmmlParser` | XML evidence & Word editability disclosure |
| **Phase 8** | Authors (1, 2, 3, 5, 8; shared/separate affiliations; reordering), References (0, 1, 5, 20; dupes/incomplete), Figures (1, 2, 6; PNG/JPG/WebP; portrait/landscape) | Live API + Flutter UI/unit verification | Boundary coverage table |
| **Phase 9** | SQLite save, close, app restart, reopen from My Papers, edit, multi-version restore | Real disk-backed `sqflite_common_ffi` + live Android emulator lifecycle test | End-to-end persistence verification |
| **Phase 10** | DOCX & PDF export across all 8 papers and layout combinations | `POST /api/v1/exports/docx` & `/pdf`; ZIP/XML validation, LibreOffice conversion check, `pdftoppm` visual inspection | `test_assets/campaign_outputs/paper_{1..8}/` |
| **Phase 11** | Full Android emulator UI/UX + responsive testing (320, 360, 375, 390, 430 px) | Live emulator interaction via ADB + `flutter test` responsive checks + screenshots | Real device screenshots in `docs/screenshots/campaign/` |
| **Phase 12** | Failure & edge-case testing (network drop, timeout, 429, malformed DOCX/PDF/images, oversized, empty, 401/expired JWT, failed save/export) | Controlled backend/client fault injection + error UI verification | Resilience table |
| **Phase 13** | Compile defect register (P0–P3), fix P0/P1 issues, re-run affected tests and full quality gates | `ruff`, `mypy`, `pytest`, `flutter analyze`, `flutter test` | `docs/49-product-defect-register.md` |
| **Phase 14** | Final QA Reports | Consolidate observed metrics without fabrication or extrapolation | `docs/47`, `docs/48`, `docs/49` |
