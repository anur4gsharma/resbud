# Resbud Final Campaign — Phase 1: Reliability & Data-Persistence Root-Cause Audit

**Audit Date:** 2026-12-01  
**Target Environment:** `https://resbud-api.onrender.com` + Flutter Android/Mobile client (`mobile/`)  
**Support Request ID:** `15081d9f-e4e2-43fa-8cfc-6867b478a3bb`  
**Phase Scope:** Independent investigation & audit only (no production source code modified).

---

## 1. Executive Summary: Generation Failures vs. Persistence Failures

The user-facing statement *"generation intermittently fails, and previously generated research papers are not reliably appearing in the saved application"* comes from **two distinct, independent defect classes** that compound one another:

1. **Generation / Backend Request Failures (`HTTP 500`, `413`, `422`) — Paper Never Received (Case A):**
   - Production logs on Render confirm that `15081d9f-e4e2-43fa-8cfc-6867b478a3bb` (and an entire wave of production requests on `2026-11-30` and `2026-12-01`) failed with `unhandled_request_error` (`HTTP 500 Internal Server Error`, client alert `"The service encountered an unexpected error. Detail: An unexpected error occurred."`), directly preceded by `HTTP 500` on `POST /api/v1/analyze` (`fe51f3f2-6f02-4243-abff-be1f791879f0`).
   - **Gemini API errors are NOT the primary cause of the `HTTP 500`s on `/api/v1/generations`.** Live production probes succeeded through Gemini (`gemini-3.1-flash-lite` fallback), and Stage 2 section generation wraps every provider call in `try/except` with fallback section synthesis (`backend/src/resbud_api/services/long_form_engine.py:128-177`).
   - Instead, **unhandled Pydantic `ValidationError` exceptions in deterministic post-LLM assembly and heuristic fallback code** raise unhandled exceptions caught by `SafeUnexpectedErrorMiddleware`:
     - `POST /api/v1/analyze` crashes in heuristic fallback `extract_bibliographic_references` -> `ReferenceInput` (`authors` > 300 chars, `venue` > 500 chars), reproduced verbatim against real repository documents (`ASEP 2 RP.docx`, `resbud.pdf`). Notice the Flutter client silently swallows `analyzeResearch` failures (`project_input_page.dart:1814-1817`), leaving the user unaware that analysis failed before `/generations` runs.
     - `POST /api/v1/generations` crashes **after** Stage 2 Gemini calls in Stage 1/3/4 assembly (`ManuscriptPlan.abstract` > 4000 chars, `PaperDraft.keywords` > 100 chars per item, `ReviewWarning.message` > 1000 chars, `PaperDraft.review_warnings` > 100 items, empty `ManuscriptPlan.sections` / `ZeroDivisionError` when only `"abstract"`/`"references"` are selected). Document Mode (`25aa709`) began forwarding longer extracted fields (`research_field`, `limitations`, `methodology`, `results`) into `/generations`, triggering these bounds reliably on real documents.
   - Additionally, `render.yaml` enforces `RESBUD_MAX_REQUEST_BODY_BYTES=4194304` (`4 MiB`), causing `413` on multi-image base64 uploads, and `ExportRequest` (`extra="forbid"`) rejects Flutter's `include_review_notes_appendix` field with `422`.

2. **Persistence & Lifecycle Failures — Paper Received or Edited, Never Saved or Silently Lost (Cases C, E, F, G):**
   - **SQLite `paper_versions` writes and `Saved Papers` queries (`listSavedManuscripts`) themselves function correctly once called** (`30` existing repository/library tests passed; Case 2 verified `paper_versions=1` and `savedPapers=1` after tapping `"Save generated paper"`).
   - **Why papers disappear or fail to save in real usage:**
     1. **No Persistence Upon Receipt (Case C / Case 5):** When `POST /api/v1/generations` succeeds, `ProjectInputPage` holds the response only in memory (`_generationResult`) and opens `_showGeneratedPreview()`. Terminating/crashing the app before clicking `"Save generated paper"` loses the entire generated paper (`projects=1, paper_versions=0, savedPapers=0`, empirically reproduced in Case 5).
     2. **`"Keep editing"` Destroys the Generated Paper (Case 3):** Choosing `"Keep editing"` in the preview dialog executes `_generationResult = null` (`project_input_page.dart:1975-1979`), discarding the generated paper with zero SQLite write (`paper_versions=0`).
     3. **Silent Persistence Abort & Stale Project State (Case E):** `_acceptGeneratedPaper` calls `if (!await _save(showMessage: false) || !mounted) return;` (`project_input_page.dart:2124-2125`). If `_save` returns `false`, `savePaperVersion` never runs; furthermore `widget.project.currentPaperVersionId` is never refreshed in state, causing stale version chips (`CASE 11`: DB active is `v3`, UI still shows `Active: v2`).
     4. **In-Flight Autosave / Manual Save Race (Case G / Case 6b):** In `PaperEditorPage`, `_performAutosave` and `_saveManualEdits` unconditionally set `_isDirty = false; _saveStatus = EditorSaveStatus.saved` after `await` completes, masking newer edits typed while saving (`CASE 6B`: UI shows `Saved`, DB holds `"First edit during save"` while editor holds `"NEWER EDIT TYPED IN FLIGHT"`).
     5. **Section Regeneration Discards Other Sections' Unsaved Edits (Case 7):** Accepting a regenerated section builds the saved `PaperVersion` from stale `_paper.sections` rather than `_sectionControllers` (`CASE 7`: v2 snapshot in DB retains `"Original method"` instead of `"UNSAVED METHOD EDIT"`).
     6. **Figure & Inline Base64 Corruption (Case F / Case 8):** `project_figures` DB schema omits columns (`category`, `title`, `target_anchor`, `placement_rationale`, `preferred_placement`, `referenced_in_text`, `placement_status`) read by `ProjectFigure.fromDatabaseRow`; reopening a project strips binary `bytes` from `project_context['figures']` without hydrating from `ProjectImageStorage` (`CASE 8`: `ctxHasBytes=false`, `structuredHasDataUri=false`); and `ProjectInputPage` generates colliding `fig_${_attachedFigures.length + 1}` IDs.

---

## 2. Support Request ID & Exact Production Failure Investigation

### 2.1 Render Log Evidence for `15081d9f-e4e2-43fa-8cfc-6867b478a3bb`

From Render MCP (`workspace: tea-da2518ojo6nc73flm3f0`, service `resbud-api` / `srv-dbt0425ckfvc73cd2s50`), instance `srv-dbt0425ckfvc73cd2s50-hhcfb` (container started `2026-12-01T03:12:47.378Z`):

| Timestamp (UTC) | Log Level / Source | Request / Event | Route | HTTP Status |
|---|---|---|---|---|
| `2026-12-01T03:13:17.442470449Z` | App error log | `unhandled_request_error request_id=fe51f3f2-6f02-4243-abff-be1f791879f0` | `POST /api/v1/analyze` | `500 Internal Server Error` |
| `2026-12-01T03:17:41.552217275Z` | App error log | `unhandled_request_error request_id=15081d9f-e4e2-43fa-8cfc-6867b478a3bb` | `POST /api/v1/generations` | `500 Internal Server Error` |
| `2026-12-01T03:17:41.552352718Z` | Uvicorn access log | `"POST /api/v1/generations HTTP/1.1" 500 Internal Server Error` | `POST /api/v1/generations` | `500` |

**Historical pattern in Render logs (`2026-11-28` vs `2026-11-30`–`2026-12-01`):**
- On `2026-11-28T16:00:57Z–16:05:36Z` (prior to commit `25aa709` deployed at `17:49:04Z`), `POST /api/v1/analyze`, `POST /api/v1/generations`, `POST /api/v1/exports/pdf`, and `POST /api/v1/exports/docx` all completed with `200 OK`.
- On `2026-11-30T15:32:54Z–16:23:03Z` across instances `7bz4j` and `8d9zh`, **8 consecutive workflow pairs** of `POST /api/v1/analyze` followed by `POST /api/v1/generations` (separated by `17s–90s`) every single time produced `unhandled_request_error` `HTTP 500` on BOTH `/analyze` and `/generations`.
- User workflow match: In `ProjectInputPage`, tapping Generate calls `/api/v1/analyze` first, catches/ignores its `500` error (`project_input_page.dart:1814-1817`), optionally waits for clarification/review (`17s–90s`, or `4m24s` for `fe51f3f2` -> `15081d9f`), and then sends `POST /api/v1/generations`, which also crashes `500`.

### 2.2 Stage-by-Stage Determination for `15081d9f-e4e2-43fa-8cfc-6867b478a3bb`

| Pipeline Checkpoint | Outcome | Evidence |
|---|---|---|
| 1. API endpoint reached | **Confirmed:** `POST /api/v1/generations` | Logged explicitly in `unhandled_request_error ... route=/api/v1/generations`. |
| 2. Authentication | **Succeeded** | `require_authenticated_subject` raises `ApiError(401, UNAUTHENTICATED)` handled by `install_error_handlers` (`api/error_handlers.py`), NOT `SafeUnexpectedErrorMiddleware`. Confirmed live probe returned `401` when unauthenticated. |
| 3. Rate limit & 4 MiB boundary | **Succeeded** | `RequestBoundaryMiddleware` wraps outside `SafeUnexpectedErrorMiddleware` (`main.py`), returning `413` directly without hitting `unhandled_request_error`; rate limiter raises `ApiError(429)`. |
| 4. Request Pydantic validation | **Succeeded** | FastAPI `RequestValidationError` returns `422` via `api/error_handlers.py` and never reaches `SafeUnexpectedErrorMiddleware`. |
| 5. Research analysis / document extraction | **Crashed earlier (`fe51f3f2` at `03:13:17Z`, 500) & client swallowed it** | Same instance `hhcfb` logged `POST /api/v1/analyze` `500` 4m24s earlier; Flutter `analyzeResearch` catch block ignores exception. On client side, locally reproduced extraction crash in `extract_bibliographic_references` when real docs (`ASEP 2 RP.docx`, `resbud.pdf`) feed long strings into `ReferenceInput`. |
| 6. Generation coordinator started | **Succeeded** | Execution entered `api/routes/generations.py` -> `generate_paper` / `generate_long_form_manuscript`. |
| 7–9. Gemini contacted / returned / truncated or malformed | **Indeterminate from prod logs; NOT the cause of HTTP 500 on `/generations`** | **Observability Gap:** `SafeUnexpectedErrorMiddleware` (`core/safe_errors.py:34-44`) logs `unhandled_request_error request_id=%s method=%s route=%s` with **zero `exc_info`, exception type, or traceback**. However, `long_form_engine.py:128-177` catches ALL exceptions inside the Gemini section loop and creates fallback sections, so a Gemini API outage, model deprecation, timeout, or malformed Gemini JSON produces a `200` fallback/partial manuscript rather than an unhandled `500`. |
| 10. JSON/Pydantic validation & Manuscript assembly | **Primary root cause of unhandled `500`** | Any `ValidationError` or `ZeroDivisionError` outside Stage 2's `try/except` (Stages 1, 3, or 4: `ManuscriptPlan`, `PaperDraft`, `ReviewWarning`, `GenerationResponse`, `section_allocation.py`) propagates to `SafeUnexpectedErrorMiddleware` -> `HTTP 500`. |
| 11. Response serialization | **Not reached / secondary if NaN/unserializable** | Fails inside Stage 3/4 Pydantic construction prior to FastAPI serialization. |
| 12. Timeout vs unexpected exception | **Unhandled Python exception** | HTTP `500` generated by `SafeUnexpectedErrorMiddleware` (`detail: "An unexpected error occurred."`), not an upstream `502`/`504` gateway timeout. |
| 13. Actual HTTP status & internal error category | **HTTP `500`, `code: "INTERNAL_ERROR"`** | Directly verified in Render Uvicorn log (`500 Internal Server Error`) and `safe_errors.py`. |

### 2.3 Live Production Verification (Synthetic Minimal Probes, `2026-12-01`)

To separate provider/infrastructure health from payload-driven crashes without exposing sensitive data:
- `GET /health/live` -> `HTTP 200` (`{"status":"alive"}`)
- `GET /health/ready` -> `HTTP 200` (`{"status":"ready"}`)
- Unauthenticated `POST /api/v1/analyze` -> `HTTP 401`, `code: "UNAUTHENTICATED"` (`request_id: c018efae-8efd-46d3-9a64-f4b20a8287b2`)
- Authenticated minimal synthetic `POST /api/v1/analyze` -> `HTTP 200` (`16s` latency; fell back to heuristic `assess_research_quality`)
- Authenticated minimal synthetic `POST /api/v1/generations` (1 section, 500 words) -> `HTTP 200` (`meta.provider_name: "gemini"`, `meta.model_name: "gemini-3.1-flash-lite"`, `duration_ms: 3066`, `section_states: [("introduction", "draft", ...)]`).

**Important production observation from live probe:** `render.yaml` configures `RESBUD_PROVIDER_MODEL=gemini-2.5-flash`, yet the live probe returned `meta.model_name: "gemini-3.1-flash-lite"`, confirming Gemini fell back along `GeminiProvider`'s fallback chain `[self._model, "gemini-3.5-flash", "gemini-3.1-flash-lite", "gemini-3.5-flash-lite"]` (`gemini_provider.py`), which also explains the `16s` latency on `/analyze` before falling back to heuristic analysis. Even under that fallback, minimal requests succeed with `HTTP 200`, proving full-document inputs trigger application-level crashes.

---

## 3. Actual Render Deployment Commit vs. Repository & Mobile Expectations

- **Live Render Service (`srv-dbt0425ckfvc73cd2s50`, `resbud-api`):**
  - Active live deploy ID: `dep-dc6s38avcj2c73d1g8e0` (`status: "live"`, finished `2026-11-30T18:34:50.911328Z`).
  - Deployed commit SHA: `ab314a5af0a58993ce95d6301c3f67060e3ba508` (`ab314a5`).
  - Local Git `HEAD -> main`: `ab314a5af0a58993ce95d6301c3f67060e3ba508` — **zero deploy drift between `main` and Render.**
- **Recent deploy timeline:**
  - `d504ca26875f3bdf65023c222c348d23` (`2026-11-20T13:46:29Z`) — baseline where `2026-11-28T16:00Z` logs succeeded.
  - `25aa709a3a46d9c6b07c3986e83f248c694892bd` (`2026-11-28T17:49:04Z`) — campaign commits modifying document-mode forwarding and mobile/backend behavior (`DEF-003`).
  - `47dce7f7f19781e12ab85ea38d58ba703a921dfa` (`2026-11-30T18:32:30Z`) -> `ab314a5af0a58993ce95d6301c3f67060e3ba508` (`2026-11-30T18:34:50Z`).
- **Mobile vs. Backend Schema Contract Mismatch (Active on `ab314a5`):**
  - `mobile/lib/features/generation/generation_models.dart` sends `include_review_notes_appendix` inside export requests, whereas `backend/src/resbud_api/domain/models.py` (`PaperDraft` / `ExportRequest`, `extra="forbid"`) has no `include_review_notes_appendix` field (rejected with `422` whenever non-null / unstripped).
  - Backend emits `completion_status = "partially_complete"` while `mobile/lib/data/local_project_repository.dart:226` checks `completion_status == 'partial'`.

---

## 4. End-to-End Generation Pipeline Failure Locations

Tracing: `Flutter request → Serialization → Auth → FastAPI → Validation → Extraction → Analysis → Planner → Gemini → Structured Output → PaperDraft → Serialization → Flutter Deserialization → Persistence → UI`:

| # | Stage & Exact Location | Defect / Crash Mechanism | Reproduction / Verification Status |
|---|---|---|---|
| **G1** | **Middleware Observability** (`backend/src/resbud_api/core/safe_errors.py:34-44`) | `SafeUnexpectedErrorMiddleware` catches every unhandled `Exception` and logs only `request_id`, `method`, `route` with **no exception type, message, or stack trace**, making production `500` root-causing blind from logs alone. | Verified in source & Render logs (`15081d9f`, `fe51f3f2`). |
| **G2** | **Heuristic Reference Extraction (`POST /api/v1/analyze`)** (`backend/src/resbud_api/services/analysis.py:190-204`, `domain/models.py`) | When `GeminiProvider.analyze_research` falls back to `assess_research_quality`, `extract_bibliographic_references` constructs `ReferenceInput` with untruncated `title` (>500), `authors` (>300/author), `venue` (>500), raising unhandled `pydantic.ValidationError` -> `HTTP 500`. | **Reproduced locally** with real docs: crashed on `ASEP 2 RP.docx` (`venue` > 500 chars) and `resbud.pdf` (`authors.8` > 300 chars, `venue` > 500 chars). |
| **G3** | **Client Silently Swallows `/analyze` Failure** (`mobile/lib/features/project_input/project_input_page.dart:1814-1817`) | `catch (e)` around `analyzeResearch` only calls `debugPrint` and clears `_isAnalyzing = false`, letting generation proceed blind with stale/incomplete parameters even when `/analyze` returned `500`. | Verified in code (`project_input_page.dart:1814-1817`). |
| **G4** | **Stage 1 Manuscript Abstract Overflow** (`backend/src/resbud_api/services/manuscript_planner.py:126-163`, `domain/manuscript_plan.py`) | `_synthesize_abstract` concatenates `research_question`, `claimed_contribution`, `methodology`, `results`, `limitations` with no length cap, exceeding `ManuscriptPlan.abstract` `max_length=4000` -> unhandled `ValidationError` (`500`). | **Reproduced locally** (`long_abstract_inputs` -> unhandled `ValidationError`). |
| **G5** | **Stage 1 Empty Sections / Divide-by-Zero** (`backend/src/resbud_api/services/section_allocation.py:149-178`) | If `desired_sections` contains only non-body sections like `["abstract"]` or `["references"]`, `active_weights` is empty -> `ZeroDivisionError` or `ManuscriptPlan.sections` empty-list `ValidationError` (`500`). | **Reproduced locally** (`only_abstract_section` -> unhandled `ValidationError`). |
| **G6** | **Stage 3 `PaperDraft.keywords` vs `ManuscriptPlan.keywords` Mismatch** (`services/long_form_engine.py:200`, `domain/models.py`, `domain/manuscript_plan.py`) | `ManuscriptPlan.keywords` allows 200-char `research_field` strings, whereas `PaperDraft.keywords` caps each keyword at 100 chars. Stage 3 fails with `ValidationError` **after** Stage 2 Gemini calls finish! | **Reproduced locally** (`long_research_field` -> `PaperDraft.keywords.0` `ValidationError`). |
| **G7** | **Stage 3 `PlannedSection.heading` vs `PaperSection.heading` Mismatch** (`domain/manuscript_plan.py`, `domain/models.py`) | `PlannedSection.heading` allows `max_length=200`, while `PaperSection.heading` caps at `150`. Any planned heading > 150 chars crashes Stage 3 `PaperDraft` assembly. | Verified in schema definitions. |
| **G8** | **Stage 4 `ReviewWarning` & Count Overflow** (`services/long_form_engine.py:230-262`, `services/figure_distributor.py:227-234`, `services/figure_planner.py:105`) | `long_form_engine.py:230-243` embeds `evidence_restrictions[0]` (sourced from `brief.project.limitations`, up to 8000 chars) into `ReviewWarning.message` (max 1000 chars) -> `ValidationError`. `all_warnings` can also exceed `GenerationResponse.review_warnings` `max_length=100`. `figure_distributor.py:227-234` concatenates 255-char filename + 1000-char rationale > 1000. `figure_planner.py:105` prepends `"Fig. N. "` to a 1000-char caption > 1000. | **Reproduced locally** (`long_limitations` -> `ReviewWarning.message` `ValidationError` in Stage 4 after Gemini calls). |
| **G9** | **Gemini JSON Schema Stripping Incomplete** (`backend/src/resbud_api/providers/gemini_provider.py`) | `clean_schema_for_gemini` strips only `{"$defs", "pattern", "additionalProperties", "const"}`, leaving `"default"`, `"minLength"`, `"maxLength"`, `"minItems"`, `"maxItems"`, which can trigger Gemini structured-output schema rejections on strict models. | Verified in `gemini_provider.py` (mitigated on `/generations` only by Stage 2 fallback). |
| **G10** | **4 MiB Request Body Cap (`413`)** (`render.yaml`, `core/request_boundary.py`) | `RESBUD_MAX_REQUEST_BODY_BYTES=4194304` applies to the entire JSON body including base64-encoded figures, rejecting multi-image payloads (~2.8–3 MiB raw image bytes -> >4 MiB base64 JSON). | Verified in `render.yaml` & `request_boundary.py`. |
| **G11** | **Export Schema Mismatch (`422`)** (`mobile/lib/features/generation/generation_models.dart`, `backend/src/resbud_api/domain/models.py`) | Flutter models carry `include_review_notes_appendix`, which `PaperDraft` (`extra="forbid"`) rejects with `422` if sent. | Verified in `models.py` vs `generation_models.dart`. |

**Backend Test Caveat:** `cd backend && .venv/bin/pytest -q` passed `268 passed` before report creation, because its unit/integration tests use short fixtures and mocked `FakeProvider`s that do not exercise real-document >500-char bibliography venues/authors, >100-char research fields, or >1000-char limitations reaching Stage 3/4 assembly. (Note: running `pytest` also dirtied `backend/tests/evaluation/results/latest_evaluation_report.json` in the working tree.)

---

## 5. Persistence & Saved Papers Failure Locations

| # | Layer / File | Defect & Exact Behavior | Failure Mode Classification |
|---|---|---|---|
| **P1** | **Post-Generation Transient State** (`project_input_page.dart:1867-1874`) | After `generationApi.generate()` resolves cleanly, the response is stored only in ephemeral `_generationResult` and shown via `_showGeneratedPreview()`. **Zero database write occurs.** Any OS background kill, crash, or back navigation discards the paper. | **C** (Displayed/received, not persisted) |
| **P2** | **`"Keep editing"` Discards Paper** (`project_input_page.dart:1975-1979`) | Selecting `"Keep editing"` in `_showGeneratedPreview()` executes `_generationResult = null;` without writing to `paper_versions`, silently losing the generated paper while UI badge remains project-input `"Unsaved"`/`"Saved"`. | **C** (Explicitly discarded without warning of paper loss) |
| **P3** | **Silent Abort in `_acceptGeneratedPaper`** (`project_input_page.dart:2124-2125`) | `if (!await _save(showMessage: false) || !mounted) return;` silently exits before `savePaperVersion` if project input validation/save fails. No error is shown; no manuscript is saved. | **E / G** (Project save gate aborts manuscript persistence silently) |
| **P4** | **Stale `widget.project.currentPaperVersionId`** (`project_input_page.dart:1126-1127, 1221, 3230`) | `ProjectInputPage` holds an immutable `widget.project` passed at push time and never updates a local `_project` state variable after generation or restore. UI continues showing the old `"Active: v2"` badge even after v3 is persisted and set active in SQLite. | **D / UI Sync** |
| **P5** | **In-Flight Autosave / Manual Save Race** (`paper_editor_page.dart:128-143, 243-263`) | `_performAutosave` / `_saveManualEdits` captures `paperSnapshot`, awaits SQLite `savePaperVersion`, and then **unconditionally** sets `_isDirty = false; _saveStatus = EditorSaveStatus.saved`. Any edits typed during the SQLite transaction vanish from the dirty flag behind a green `"Saved"` badge and are lost if the user exits. | **G** (False `"Saved"` state over unpersisted edits) |
| **P6** | **Section Regeneration Ignores Unsaved Edits in Other Sections** (`paper_editor_page.dart:667-705`) | Accepting a regenerated section clones `_paper.sections` rather than reading `_sectionControllers[id].text`. Unsaved edits in other sections are omitted from the newly saved `PaperVersion` snapshot (`CASE 7`). | **E / F** (Silent regression of unsaved edits in persisted version) |
| **P7** | **Figure Insertion Not Wired to Manuscript & Unawaited Save** (`paper_editor_page.dart:792-806`) | `_pickAndInsertFigure` inserts into `project_figures`, triggers `_saveManualEdits()` unawaited, and never appends the new figure to `_paper.figures`, leaving manuscript figure metadata incomplete and save status racy. | **F** |
| **P8** | **`project_figures` Schema vs `ProjectFigure.fromDatabaseRow` Drift** (`local_project_repository.dart:1009-1026` vs `project_figure.dart:76-116`) | `project_figures` SQL table creates only `(id, project_id, name, caption, mime_type, size_bytes, width, height, storage_key, created_at)`, omitting `category`, `title`, `target_anchor`, `placement_rationale`, `preferred_placement`, `referenced_in_text`, `placement_status` read by `fromDatabaseRow`. | **F** (Figure placement metadata dropped across reopen) |
| **P9** | **Figure Binary Rehydration & Inline Base64 Duplication** (`project_input_page.dart:1805, 1985-2122, 2322, 3545`, `docx_document_canvas.dart`) | `getProject` strips `bytes` from `project_context['figures']` without loading from `ProjectImageStorage`, so reopening a project yields `cachedBytes == null` and `toStructuredFigureMap()` omits `data_uri` (`CASE 8`). Meanwhile `_embedFiguresInPaper` uses `(pIdx % stride == 0 \|\| pIdx == pCount - 1)` which duplicates figures across paragraphs, and generates colliding IDs `'fig_${_attachedFigures.length + 1}'` after delete+add. | **F** |
| **P10** | **Editor Version Load & Review Appendix State Bugs** (`paper_editor_page.dart:1233-1260, 2268`, `main.dart:1095-1100`) | `_loadVersion` neither disposes/removes controllers for sections deleted in older/other versions nor resets `_saveStatus = EditorSaveStatus.saved`. `_includeReviewNotesAppendix` toggle never sets `_isDirty` or persists. `_openManuscript` in `main.dart` loads `getCurrentPaperVersion` before respecting a specific historical `manuscript.id` if `onlyCurrent` is false. `SavedManuscript.fromJoinedRow` checks `completion_status == 'partial'` instead of `'partially_complete'`. | **D / UI Sync** |

---

## 6. State Semantics Audit (Saved / Unsaved / Draft Badges)

Resbud currently conflates research-input persistence, manuscript existence, and editor dirty state across four separate UI surfaces:

| Surface & Key/Location | Rendered States | What It Actually Checks | Missing / Misleading Semantics |
|---|---|---|---|
| **Project Input AppBar** (`project_input_page.dart:2857-2874`, `ValueKey('project-save-status-badge')`) | `Saving…`, `Unsaved`, `Saved` | `_saving` / `_isDirty` on **research input form controllers only**. | **Critical:** Never reflects generated paper persistence. Shows `"Saved"` even when `_generationResult` was discarded via `"Keep editing"` or failed to save, leading users to believe their paper is safe (`CASE 1`, `CASE 3`). |
| **Home / Projects Tab Card** (`main.dart:1531, 1605-1610`) | `Draft Ready` (green/saved style badge) or absent | `project.currentPaperVersionId != null` (`hasGeneratedPaper`). | Only indicates *some* `PaperVersion` exists on the project; does not distinguish partial drafts, generation failure, or edited manuscripts vs clean generated drafts. |
| **Saved Papers Tab Card** (`main.dart:864-875`, `local_project_repository.dart:226-250`) | `Unfinished draft` (amber) or `Saved` (green) | `m.isUnfinishedDraft` (`completion_status == 'partial' \|\| hasMissingSections \|\| sections.isEmpty`). | Backend returns `completion_status: "partially_complete"`, **not** `"partial"` — causing incomplete generated manuscripts without `missing_sections` metadata to display `"Saved"`. |
| **Paper Editor AppBar** (`paper_editor_page.dart:997-1049`, `ValueKey('save-status-badge')`) | `Saving…`, `Save failed`, `Unsaved`, `Saved` | `_isSaving`, `_saveStatus`, `_isDirty`. | Race in autosave/manual save overwrites `_isDirty = false` / `saved` even when user typed while save was in flight (`CASE 6B`). `_includeReviewNotesAppendix` never triggers `Unsaved`. Also no distinction for *"Recovered from previous version"*. |

**Required Semantic Separation:** Resbud does not explicitly track or render the full 8-state matrix required for user trust: *(1) Research inputs saved, (2) Generation in progress, (3) Generation failed, (4) Paper generated (not yet saved/unsaved), (5) Manuscript saved, (6) Manuscript has unsaved changes, (7) Manuscript save failed, (8) Paper recovered from a previous version.*

---

## 7. 12-Case Reproduction Matrix (Observed Database & UI Results)

All cases were executed in automated Flutter widget + real `sqflite_common_ffi` tests against `ProjectInputPage`, `PaperEditorPage`, `ProjectFigure`, and `LocalProjectRepository` (`flutter test` runs on `2026-12-01`), plus 30 existing repository/persistence tests (`+30: All tests passed!`). Backend failure variants were reproduced separately in Python (`pytest` + real document inputs).

| Case | Scenario | Observed SQLite Records (`projects` / `paper_versions` / `project_figures` / `project_image_blobs`) | Observed UI State & Defect Diagnosis |
|---|---|---|---|
| **1** | Create project, save, close and reopen | `projects=1, paper_versions=0, project_figures=0, project_image_blobs=0`; `title="Case 1 Updated"`, `currentVer=null`, `savedPapers=0` | `project-save-status-badge = "Saved"`. Project inputs persist reliably across close/reopen. Saved Papers count is 0 (expected; no paper generated). |
| **2** | Create project, generate, then save (`"Save generated paper"`) | Before accept: `projects=1, paper_versions=0`. After accept: `projects=1, paper_versions=1, savedPapers=1, v=1` | `previewDialog=true`. **Paper is NOT written on generation arrival**; only written after user explicitly taps `"Save generated paper"` in the modal dialog. |
| **3** | Generate without manually saving inputs first + tap `"Keep editing"` | `dbBeforeKeep={projects:1, paper_versions:0}`, `dbAfterKeep={projects:1, paper_versions:0}`, `projectTitleInDb="Case 3 Draft"` (stale), `currentVer=null` | `project-save-status-badge = "Unsaved"`. **Defect:** Generated paper is destroyed (`_generationResult = null`) without saving either inputs or manuscript. |
| **4** | Generate and immediately navigate away (`arrow_back` -> `"Discard changes"`) | `apiGenerateCalls=1`, `db={projects:1, paper_versions:0, project_figures:0, project_image_blobs:0}` | `discardPrompt=true` warns only about unsaved input form; in-flight generation returns to unmounted/discarded widget, never persisted (`paper_versions=0`). |
| **5** | Generate and terminate app after receiving response | `db={projects:1, paper_versions:0, project_figures:0, project_image_blobs:0}`, `savedPapers=0` | `previewVisible=true` right before app termination (`dispose`/`close`). Because nothing is persisted until user taps `"Save generated paper"`, **the received paper is completely lost**. |
| **6** | Edit existing saved manuscript and save (`button-save-edits`) | `versions=2`, `latestIntro="Edited intro v2"` persisted in `paper_versions` | `badgeBefore="Unsaved"`, `badgeAfter="Saved"`. Synchronous non-overlapping manual save works cleanly. |
| **6b** | *(Supplement)* Type newer edit while save/autosave is in flight (`120ms` DB delay) | `paper_versions` latest contains `"First edit during save"` (NOT `"NEWER EDIT TYPED IN FLIGHT"`) | **`save-status-badge = "Saved"`** falsely displays while editor contains `"NEWER EDIT TYPED IN FLIGHT"`. Confirmed data-loss race. |
| **7** | Regenerate one section (`introduction`) while another (`methodology`) has unsaved edits, then accept | `versions=2`, `savedMethodInV2="Original method"` (**unsaved edit dropped from v2 snapshot**) | `badgeAfterRegen="Unsaved"`, `editorMethodText="UNSAVED METHOD EDIT"`. If user leaves or relies on v2 export, `"UNSAVED METHOD EDIT"` is missing from v2. |
| **8** | Save project containing images, close, reopen | `projects=1, paper_versions=1, project_figures=2, project_image_blobs=2`, `tableFigStorageKeys=[.../fig_1_arch.png, .../fig_2_plot.png]` | Blobs exist in SQLite (`project_image_blobs`), **BUT** reopened `project.projectContext['figures']` has `ctxHasBytes=false` and `ProjectFigure.toStructuredFigureMap()` has `structuredHasDataUri=false` without an explicit `ProjectImageStorage` hydration pass. |
| **9** | Save project containing multiple images and equations | `savedFigCount=2`, `v1Sections=1`, `paper_versions=1` | LaTeX math (`$...$`, `$$...$$`) and `figures` metadata list save cleanly inside `paper_json` once `savePaperVersion` runs; downstream image rendering on reopen suffers from Case 8 / `_embedFiguresInPaper` placeholder fallback. |
| **10** | Reopen an older saved manuscript (`v1` when `v2` is current) | `v1Id` & `v2Id` both in DB; `listSavedManuscripts(onlyCurrent: true) = [v2]`, `listSavedManuscripts(onlyCurrent: false) = [v2, v1]` | Repository supports fetching `v1` and `v2`, but `main.dart:1095-1100` (`_openManuscript`) prioritizes `getCurrentPaperVersion` if `onlyCurrent` filtering/lookup isn't forced to the selected `manuscript.id`. |
| **11** | Restore a previous version (`v1` from `v2`) | `dbVersions=3`, `dbCurrentVerId == v3Id` | **Defect:** UI chip still renders **`[Active: v2]`** instead of `Active: v3` because `widget.project.currentPaperVersionId` is never refreshed in `ProjectInputPage`. |
| **12** | Attempt generation after a network interruption (`failNetworkCount=1`) | Before retry: `db={projects:1, paper_versions:0}`. After tapping Generate again -> Save: `paperVersionsAfterSave=1` | `errorVisible=true` (`Could not reach the generation service...`), `calls1=1`, `calls2=2`, `saveDialog=true`. Retry cleanly recovers once user re-initiates generation and saves. |

---

## 8. Root Causes with Supporting Evidence

1. **Blind `500` Middleware + Unguarded Deterministic Pydantic Bounds (Generation Pipeline):**
   - `SafeUnexpectedErrorMiddleware` (`safe_errors.py:34-44`) strips all error diagnostics from production logs (`unhandled_request_error`), while deterministic post-LLM assembly in `/analyze` (`extract_bibliographic_references`) and `/generations` (`manuscript_planner.py`, `section_allocation.py`, `long_form_engine.py`, `figure_distributor.py`, `figure_planner.py`) enforces tighter Pydantic constraints (`ReferenceInput.venue <= 500`, `authors <= 300`, `ManuscriptPlan.abstract <= 4000`, `PaperDraft.keywords <= 100`, `PaperSection.heading <= 150`, `ReviewWarning.message <= 1000`, `review_warnings <= 100`) than upstream inputs allow.
   - Evidence: Render logs (`15081d9f` -> `500`, `fe51f3f2` -> `500`, 8/8 real-doc failure pairs on `2026-11-30`), live probes succeeding on minimal synthetic inputs (`200`), and local crash reproductions on real docs (`ASEP 2 RP.docx`, `resbud.pdf`) and boundary fixtures.
2. **Non-Transactional Generation-to-Persistence Flow (Persistence Pipeline):**
   - Generated manuscripts live purely in ephemeral UI state (`_generationResult`) until the user completes two fragile steps: tapping `"Save generated paper"` (not `"Keep editing"`) AND passing an un-signaled `_save(showMessage: false)` call.
   - Evidence: Matrix Cases 2, 3, 4, 5 prove `paper_versions = 0` after generation receipt unless `"Save generated paper"` runs and `_save()` returns `true`.
3. **State Management & Schema Gaps in Editor / Figure Storage:**
   - Unconditional dirty-flag clearing after async saves (`CASE 6B`), stale section controller bypass during section regeneration (`CASE 7`), immutable `widget.project` blocking version badge refresh (`CASE 11`), unhydrated figure bytes after reopen (`CASE 8`), missing `project_figures` columns, `completion_status` enum mismatch (`'partial'` vs `'partially_complete'`), and `_openManuscript` / `_loadVersion` stale-state bugs.

---

## 9. Fixes Required (Prioritized)

### P0 — Critical Production & Data-Loss Fixes
1. **Production Observability (`backend/src/resbud_api/core/safe_errors.py`):** Log structured safe diagnostics (`exc_type`, `exc_module`, top internal frame/traceback lines scrubbed of user text/secrets, `request_id`) via `logger.exception` or sanitized traceback formatting inside `SafeUnexpectedErrorMiddleware`.
2. **Eliminate Unhandled Validation & Arithmetic Crashes in `/analyze` & `/generations`:**
   - Align and safely normalize/truncate all deterministic model constructions before validation:
     - `extract_bibliographic_references` (`analysis.py`): truncate `title` (500), per-author strings (300), `venue` (500), `doi`, `url`.
     - `manuscript_planner.py`: cap synthesized `abstract` <= 4000 chars (`ManuscriptPlan.abstract`); align `PlannedSection.heading` (150) and `ManuscriptPlan.keywords` (100/item); guard `section_allocation.py` when `desired_sections` excludes body sections (`ZeroDivisionError` / empty sections fallback).
     - `long_form_engine.py`, `figure_distributor.py`, `figure_planner.py`: clamp `keywords` (<=100), `ReviewWarning.message` (<=1000), `review_warnings` list length (<=100), and `"Fig. N. {caption}"` (<=1000).
   - Wrap post-LLM Stage 3/4 normalization with structured fallback/warning emission instead of raw `500` crashes; add graceful error surfacing in Flutter when `analyzeResearch` fails cleanly instead of silent `debugPrint`.
3. **Persist Generated Manuscripts Automatically Upon Receipt:**
   - Immediately write the generated manuscript (and current dirty project inputs if valid, or persist the manuscript version directly against the project record) inside `ProjectInputPage` **before** opening `_showGeneratedPreview()`, marking the version's origin/completion state accurately (`generation`).
   - Change `"Keep editing"` so it never deletes `_generationResult` or drops a persisted paper, and surface explicit error feedback if saving fails in `_acceptGeneratedPaper` (never silently `return`).
4. **Fix Paper Editor Save Race & Regeneration Controller Sync:**
   - Track a monotonic revision counter (`_editRevision`) incremented on every controller/title/abstract/appendix edit; clear `_isDirty = false; _saveStatus = EditorSaveStatus.saved` ONLY if `savedRevision == _editRevision` (otherwise keep `unsaved` and reschedule autosave).
   - Sync all `_sectionControllers`, title, abstract, and `_includeReviewNotesAppendix` into `updatedPaper` before saving a regenerated section.

### P1 — High-Priority Schema, Figure & UI State Fixes
5. **Fix Figure Persistence, ID Generation & Hydration:**
   - Migrate SQLite schema (`project_figures`) to add `category`, `title`, `target_anchor`, `placement_rationale`, `preferred_placement`, `referenced_in_text`, `placement_status`.
   - Use UUID/unique IDs instead of `'fig_${_attachedFigures.length + 1}'`; hydrate `ProjectFigure.cachedBytes` via `ProjectImageStorage` on project load; fix `_embedFiguresInPaper` stride logic so figures aren't duplicated; persist figure additions in `_pickAndInsertFigure` cleanly into both DB and `_paper.figures` (`await` before clearing dirty state).
6. **Fix UI Refresh, Historical Version Opening, & Completion Status Mismatch:**
   - Hold mutable `_currentProject` in `ProjectInputPage` and update it from repository return values after save, generation, and restore.
   - Fix `SavedManuscript.fromJoinedRow` (`local_project_repository.dart:226`) to treat `'partially_complete'` (and `'partial'`) as `isUnfinishedDraft = true`.
   - Fix `_openManuscript` (`main.dart`) so opening a specific non-current version opens that exact version rather than redirecting to `getCurrentPaperVersion`.
   - Fix `_loadVersion` in `PaperEditorPage` to dispose removed section controllers and reset `_saveStatus = EditorSaveStatus.saved`.
   - Remove/align `include_review_notes_appendix` with `ExportRequest` in `backend/src/resbud_api/domain/models.py` (or strip on client if unsupported).
7. **Clarify 8-State Semantics in UI Badges:** Separate `"Inputs Saved"` vs `"Manuscript Saved / Unsaved / Generating / Failed / Unfinished Draft / Recovered"` badges so Project Input status never impersonates Manuscript status.

### P2 — Capacity & Transport Hardening
8. **Image Payload Transport (`413` Mitigation):** Increase `RESBUD_MAX_REQUEST_BODY_BYTES` headroom or upload figures separately / strip redundant base64 duplicates before `POST /api/v1/generations`.
9. **Clean `clean_schema_for_gemini`:** Strip `"default"`, `"minLength"`, `"maxLength"`, `"minItems"`, `"maxItems"` or audit against current Gemini structured output requirements to minimize `2.5-flash -> 3.1-flash-lite` fallbacks and `16s` latencies.

---

## 10. Regression Tests Required

1. **Backend Integration Tests with Unmocked Real-Document Fixtures:**
   - `POST /api/v1/analyze` on real `ASEP 2 RP.docx` and `resbud.pdf` (both primary LLM path and heuristic fallback `assess_research_quality`), asserting `HTTP 200` and bounded `ReferenceInput` fields.
   - `POST /api/v1/generations` boundary tests covering: `research_field` 200 chars, `limitations` 8000 chars, abstract inputs > 4000 chars, `desired_sections=["abstract"]`, >100 warnings, 1000-char figure captions, asserting `HTTP 200` with zero unhandled `ValidationError`/`ZeroDivisionError`.
   - `POST /api/v1/exports/docx` & `/pdf` with Flutter's exact `PaperDraft` + `include_review_notes_appendix` payload.
   - Middleware test verifying unhandled exceptions emit safe sanitized `exc_type` + `request_id` without leaking user content or JWTs.
2. **Flutter + SQLite Persistence Regression Tests (Cases 1–12 + 6b):**
   - Immediate persistence on generation arrival (survives `"Keep editing"` and app kill / `dispose` right after response).
   - Autosave/manual-save revision-counter race test (typing during delayed `savePaperVersion` keeps `Unsaved` badge and triggers follow-up save preserving newest text).
   - Section regeneration preserving concurrent unsaved edits in other sections.
   - `project_figures` migration + save + reopen hydration test verifying non-null image bytes/data URIs, non-colliding IDs after delete+add, and no duplicate paragraph embedding.
   - Version restore refreshing `ProjectInputPage`'s active version chip (`Active: v3`) and opening historical `v1` cleanly without redirecting to `v2`.
   - `completion_status == "partially_complete"` rendering `"Unfinished draft"` in Saved Papers library.

---

## 11. Release Blockers

The following items **must** be resolved and verified on production + device before release:

- **BLOCKER 1:** Production `HTTP 500` crashes on `/api/v1/analyze` and `/api/v1/generations` for real-world document inputs (`G2`, `G4`–`G8`), verified on deployed Render backend (`ab314a5`).
- **BLOCKER 2:** Blind exception logging in `SafeUnexpectedErrorMiddleware` (`G1`) preventing incident triage from Render logs.
- **BLOCKER 3:** Zero persistence upon generation arrival + `"Keep editing"` discarding `_generationResult` (`P1`, `P2`, `P3`).
- **BLOCKER 4:** Editor in-flight save race marking unpersisted edits as `"Saved"` (`P5`) and section regeneration dropping other sections' unsaved edits (`P6`).
- **BLOCKER 5:** Stale figure binary/metadata loss on project reopen & schema column mismatch (`P8`, `P9`), plus `422`/`413` export/upload incompatibilities (`G10`, `G11`).
