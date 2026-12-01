# Resbud Final Campaign — Generation & Persistence Reliability Fixes

**Date:** 2026-12-01  
**Verified Source Commit:** `ffe87c5de9a6df5783e2350aef7656d313d07203` (`fix/final-product-reliability` & `main`)  
**Previous Baseline:** `ab314a5af0a58993ce95d6301c3f67060e3ba508`  
**Audit Reference:** [docs/51-final-reliability-root-cause-audit.md](./51-final-reliability-root-cause-audit.md)

---

## 1. Summary of Changes

This document records the concrete backend, database, and Flutter fixes implemented to eliminate production `HTTP 500` generation/analysis failures, `HTTP 422`/`413` schema/transport incompatibilities, non-transactional manuscript loss, editor save races, and broken SQLite figure rehydration.

All production fixes reside in commit `ffe87c5de9a6df5783e2350aef7656d313d07203`, deployed cleanly to `https://resbud-api.onrender.com` (`dep-dc74gkhsrm7s73cgn30g`) and packaged into `releases/android/Resbud-release.apk`.

---

## 2. Backend Generation, Schema & Observability Fixes

| Issue ID | File(s) Modified | Root Cause Addressed | Implemented Fix |
|---|---|---|---|
| **G1** | `backend/src/resbud_api/core/safe_errors.py` | `SafeUnexpectedErrorMiddleware` logged `unhandled_request_error` with zero exception type, origin, or validation field location (`15081d9f`, `fe51f3f2`). | Added `_sanitized_exception_metadata(exc)` emitting safe `exc_type`, traceback leaf `frame` (`basename:lineno:func`), and `detail_locs` (`loc:type` for Pydantic `ValidationError`) in logs without leaking user research text, prompts, API keys, or JWTs. |
| **G2** | `backend/src/resbud_api/services/analysis.py` | Heuristic reference extraction (`extract_bibliographic_references`) passed untruncated strings into `ReferenceInput`, raising unhandled `ValidationError` (`500`) on real `.docx`/`.pdf` files (`ASEP 2 RP.docx`, `resbud.pdf`). Also `assess_research_quality` could overflow `research_question` / `objectives`. | Clamped `ReferenceInput` fields safely prior to construction: `title` (`[:500]`), `authors` (`[:300]` per entry, max 20 authors), `venue` (`[:500]`), `doi` (`[:200]`), `url` (`[:500]`); clamped synthesized `research_question` (`[:3995] + "?"` / `[:3900]`) and `objectives` (`[:900]`). |
| **G4** | `backend/src/resbud_api/services/manuscript_planner.py` | `_synthesize_abstract` exceeded `ManuscriptPlan.abstract` (`4000` chars); keywords/headings/IDs/purpose could exceed `PaperDraft` limits. | Bounded keywords (`<=100`), clamped synthesized abstract cleanly (`<=4000`), and capped `PlannedSection.id` (`[:40]`), `heading` (`[:150]`), and `purpose` (`[:800]`). |
| **G5** | `backend/src/resbud_api/services/section_allocation.py` | Selecting only non-body sections (e.g., `["abstract"]` or `["references"]`) left `active_weights` empty, causing `ZeroDivisionError` or empty `ManuscriptPlan.sections`. | Guarded with `active_weights = mapped_weights or base_weights` and `sum_weights = sum(active_weights.values()) or 1.0`. |
| **G6, G7, G8 + Error Taxonomy** | `backend/src/resbud_api/services/long_form_engine.py`, `services/figure_planner.py`, `services/figure_distributor.py` | (1) Post-LLM Stage 3/4 assembly failed `ValidationError` when `research_field` (`>100`), `PlannedSection.heading` (`>150`), `ReviewWarning.message` (`>1000`), `Fig. N. {caption}` (`>1000`), or `review_warnings` (`>100`) overflowed. (2) Total provider failures could mask real errors behind fake completed fallback drafts. | Clamped `PaperDraft` fields (`title[:300]`, `abstract[:6000]`, `keywords[:100]` max 10, `sections[:15]`, `references[:50]`, `heading[:150]`), figure captions (`<=1000`), and distributor warnings (`<=1000`); deduplicated, severity-sorted, and capped `all_warnings` at `100`. Added `_map_provider_exception_status` (`504` timeout, `429` rate limit, `503` unavailable, `502` upstream error) and raised `ResbudError` when `succeeded_sections == 0` so total outages return truthful classified failures while partial runs preserve usable completed sections. |
| **G9** | `backend/src/resbud_api/providers/gemini_provider.py` | `clean_schema_for_gemini` left JSON Schema keywords (`default`, `minLength`, `maxLength`, `minItems`, `maxItems`, `format`, `exclusiveMinimum`, `exclusiveMaximum`) that can reject strict structured outputs. | Extended `clean_schema_for_gemini` to strip those unsupported schema keys recursively before dispatching structured-output calls. |
| **G10** | `render.yaml` | `RESBUD_MAX_REQUEST_BODY_BYTES="4194304"` capped multi-figure base64 payloads prematurely. | Updated `render.yaml` `RESBUD_MAX_REQUEST_BODY_BYTES` from `"4194304"` to `"10485760"` (10 MiB). *(Note: Blueprint sync is required on Render Free Tier for live container env overrides to update.)* |

---

## 3. Flutter & SQLite Persistence, State & Export Fixes

| Issue ID | File(s) Modified | Root Cause Addressed | Implemented Fix |
|---|---|---|---|
| **P1, P2, P3** | `mobile/lib/features/project_input/project_input_page.dart` | Generated manuscripts lived only in ephemeral `_generationResult`; OS kill discarded generated papers; `"Keep editing"` cleared `_generationResult = null` with zero DB write; `_acceptGeneratedPaper` aborted silently on `_save(showMessage: false)`. | Persisted generated papers **immediately** via `_persistGeneratedPaper` upon generation receipt **before** presenting the preview dialog; removed destructive nulling in `"Keep editing"`; added explicit retry banner/action (`Retry Save`) if persistence fails; added generation epoch/concurrency guard against stale or duplicate responses. |
| **G3** | `mobile/lib/features/project_input/project_input_page.dart` | `analyzeResearch` failures (`401`, `403`, `429`, `422`, `413`, or transient backend errors) were silently swallowed. | Classified `analyzeResearch` failures: auth/quota/validation/payload-too-large errors abort cleanly and surface `supportDetail`; transient failures display `_analysisWarningMessage` transparently while preserving user inputs. |
| **P4 & State Semantics** | `mobile/lib/features/project_input/project_input_page.dart`, `mobile/lib/data/local_project_repository.dart`, `mobile/lib/features/paper_editor/paper_editor_page.dart` | Immutable `widget.project` showed stale version chips after generate/restore; `completion_status == 'partial'` missed backend `'partially_complete'`; Project Input AppBar conflated input saves with manuscript saves; editor lacked recovered-version indication. | Maintained mutable `_currentProject` updated across save, generation, restore, and editor return; fixed `SavedManuscript.fromJoinedRow` to match `completionStatus == 'partial' \|\| completionStatus == 'partially_complete'`; added dedicated `manuscript-save-status-badge` distinct from `project-save-status-badge`; added `recovered-version-badge` in `PaperEditorPage` when `restored_from_version_number` is set. |
| **P5, P6** | `mobile/lib/features/paper_editor/paper_editor_page.dart` | Concurrent edits typed during async save/autosave were masked by unconditional `_isDirty = false` / `Saved`; accepting regenerated section cloned `_paper.sections` instead of reading live `_sectionControllers`; failed DB saves could mislead dirty status. | Introduced monotonic `_editRevision` counter checked after async persistence so in-flight edits preserve `Unsaved` and trigger follow-up save; failed saves retain editor contents and show SnackBar with `Retry Save` (`"Could not save your changes. Your unsaved edits are preserved in the editor."`); added `_snapshotPaperFromControllers` so section regeneration preserves edits across all sections; `onToggleAppendix` marks dirty and updates `_paper`. |
| **P7, P8, P9** | `mobile/lib/data/project_figure.dart`, `mobile/lib/data/local_project_repository.dart`, `mobile/lib/features/project_input/project_input_page.dart`, `mobile/lib/features/paper_editor/paper_editor_page.dart`, `mobile/lib/features/docx_viewer/docx_document_canvas.dart` | `project_figures` table omitted placement metadata columns; `updateProjectInputs` left orphaned deleted figure rows; reopened projects omitted hydrated bytes/`data_uri`; `_embedFiguresInPaper` duplicated figures and suffered `fig_${length+1}` ID collisions; `_pickAndInsertFigure` didn't sync `_paper.figures` or await save. | Bumped `currentDatabaseSchemaVersion` to `4` with idempotent `v3 -> v4` `ALTER TABLE project_figures` migration (`PRAGMA table_info`); included all placement columns in `ProjectFigure.toDatabaseRow()`; pruned removed figure rows in `updateProjectInputs`; added `listHydratedProjectFigures` and `_hydrateProjectFigures()` + `_nextFigureNumber()`; removed duplicate stride injection in `_embedFiguresInPaper`; wired viewer fallback to `widget.paper.figures` (`dataUri`); updated `_pickAndInsertFigure` to sync `_paper.figures` and await `_saveManualEdits()`. |
| **P10** | `mobile/lib/main.dart`, `mobile/lib/data/local_project_repository.dart`, `mobile/lib/features/paper_editor/paper_editor_page.dart` | `_openManuscript` opened `getCurrentPaperVersion` instead of the selected historical version ID; `_loadVersion` left stale section controllers/save status. | Added `getPaperVersion(versionId)` and updated `_openManuscript` to load the selected `manuscript.id` first; updated `_loadVersion` to dispose stale controllers cleanly and reset `_saveStatus = EditorSaveStatus.saved`. |
| **G11** | `mobile/lib/features/export/docx_export_client.dart` | Export JSON bodies forwarded `include_review_notes_appendix` inside `PaperDraft` where `extra="forbid"` returned `HTTP 422`. | Added `_encodeExportPaper` stripping `include_review_notes_appendix` from export JSON payloads in both `exportDocx` and `exportPdf` while keeping the query parameter intact. |

---

## 4. Verification Summary

- **Backend Test & Static Analysis Gate (post-edit on `ffe87c5`):**
  - Added regression suite: `backend/tests/test_final_reliability_regression.py` (and import formatting cleanup in `test_docx_export_api.py`, `test_pdf_export_api.py`).
  - `cd backend && uv run pytest -q` → **`280 passed, 1 warning in 21.25s`**
  - `cd backend && uv run ruff check src tests` → **`All checks passed!`**
  - `cd backend && uv run mypy src` → **`Success: no issues found in 52 source files`**
- **Mobile Test & Static Analysis Gate (post-edit on `ffe87c5`):**
  - Added regression suite: `mobile/test/final_reliability_regression_test.dart` (plus updated expectations in existing integration/widget tests).
  - `cd mobile && flutter analyze` → **`No issues found! (ran in 2.5s)`**
  - `cd mobile && flutter test -r compact -j 2` → **`+324: All tests passed!`**
