# Scientific Figure, Chart & Image Management Redesign (`docs/57-scientific-figure-system-implementation.md`)

**Forensic Audit:** [docs/56-scientific-figure-system-audit.md](file:///home/anur4gsharma/college/CP/FODS/docs/56-scientific-figure-system-audit.md)  
**Golden Visual Reference:** `2607.01904v3.pdf`

---

## 1. Canonical Figure Model & Wire Contracts

- **Backend Model** ([backend/src/resbud_api/domain/models.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/domain/models.py)):
  - Extended `StructuredFigure` with canonical v2 fields (`figure_id`, `asset_id`, `original_filename`, `image_dimensions`, `original_asset_reference`, `figure_type`, `alt_text`, `related_section_id`, `placement_anchor_id`, `preferred_width`, `placement_priority`, `reading_order`, `figure_group_id`, `panel_label`, `source_provenance`, `approval_status`, `analysis_confidence`, `quality_warnings`) while preserving backward-compatible field syncing via `_sync_canonical_figure_fields`.
  - Added `FigurePlanRequest` and `FigurePlanResponse` and endpoint `POST /api/v1/figures/analyze-plan` in [backend/src/resbud_api/api/routes/analysis.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/api/routes/analysis.py).
  - Synchronized [contracts/paper-draft.schema.json](file:///home/anur4gsharma/college/CP/FODS/contracts/paper-draft.schema.json), [contracts/generation-request.schema.json](file:///home/anur4gsharma/college/CP/FODS/contracts/generation-request.schema.json), [contracts/openapi.yaml](file:///home/anur4gsharma/college/CP/FODS/contracts/openapi.yaml), and `docs/` mirrors.
- **Mobile Model & Persistence** ([mobile/lib/data/project_figure.dart](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/data/project_figure.dart), [mobile/lib/data/local_project_repository.dart](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/data/local_project_repository.dart), [mobile/lib/features/generation/generation_models.dart](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/generation/generation_models.dart)):
  - Added `ProjectFigure.generateStableFigureId()` generating `FIG-XXXXX` identifiers independent of display order.
  - Bumped SQLite `currentDatabaseSchemaVersion` to `5` with automatic `ALTER TABLE project_figures` migration for canonical columns and added `listReusableFiguresAcrossProjects` for cross-project asset restoration.

---

## 2. Multimodal Image Analysis & Semantic Placement Engine

- **Image Analysis** ([backend/src/resbud_api/services/figure_analyzer.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/figure_analyzer.py)):
  - Added `inspect_figure_pixels()` using Pillow to extract real pixel dimensions, aspect ratios, SHA-256 `ASSET-XXXXXXXXXX` IDs, and print-readability `quality_warnings` without fabricating numerical values or captions.
  - Auto-promotes wide diagrams (`aspect >= 1.85`), broad architectures, and multi-panel figures to `full_width`.
- **Placement Planner & Anchor Resolution** ([backend/src/resbud_api/services/figure_planner.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/figure_planner.py), [backend/src/resbud_api/services/figure_distributor.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/figure_distributor.py)):
  - Added `document_template`-aware captioning (`Fig. N: ...` for `ieeetran_research_article`, `Fig. N. ...` otherwise) and user-approval locking.
  - Added structured figure anchor node resolution (`<!-- FIG_ANCHOR: FIG-... -->` / `[[FIG_ANCHOR:FIG-...]]`), global sequential `1..N` renumbering across all sections, and prose `Fig. K` / `Figure K` / `FIG-XXXXX` synchronization on reorder/insertion/deletion.

---

## 3. Image Processing, Scientific Chart Style & Export Layout

- **Lossless Raster & Aspect-Safe Scaling** ([backend/src/resbud_api/services/image_processor.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/image_processor.py)):
  - Preserves lossless PNG for diagrams, plots, and screenshots (reserving quality-92 JPEG for photographs), trims excessive uniform white borders (>6%), raises `MAX_FIGURE_PIXEL_DIM` to `2400`, and scales figures cleanly to publication column/page bounds without `120 pt` shrinkage.
- **Publication Chart Generator** ([backend/src/resbud_api/services/chart_generator.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/chart_generator.py)):
  - Renders at true column/full-width dimensions (`3.48 in` / `7.10 in`, 300 DPI PNG or vector SVG/PDF) with white backgrounds, sans-serif `7–8.5 pt` labels, hidden top/right spines, grayscale-safe line styles/markers/hatches, multi-series support, and `(A)/(B)/(C)/(D)` multi-panel figures.
- **DOCX, PDF & Preview**:
  - Updated [markdown_renderer.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/markdown_renderer.py), [docx_export.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/docx_export.py), [ieeetran_pdf.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/ieeetran_pdf.py), [figure_export_resolver.dart](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/export/figure_export_resolver.dart), and [docx_document_canvas.dart](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/docx_viewer/docx_document_canvas.dart) to support `figure_id`, full-width multi-panel charts (`w:num="1"` -> `w:num="2"` in DOCX, `SpanTop` in PDF), and higher portrait height bounds.

---

## 4. Responsive Mobile-First Figure Management UI

- Upgraded [project_input_page.dart](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/project_input/project_input_page.dart) and [paper_editor_page.dart](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/paper_editor/paper_editor_page.dart):
  - Decodes real pixel dimensions on upload and persists immediately to durable SQLite + file storage.
  - Displays tappable image thumbnails opening a zoomable full-resolution `InteractiveViewer` dialog, canonical `FIG-XXXXX` ID + pixel dimensions, overflow `PopupMenuButton` (zero horizontal clipping), editable caption/description/alt-text/anchor/width/priority/approval fields, **"Restore Saved"** cross-project asset picker, and interactive **"Review Figure Placement Plan"** modal before applying Auto-Plan suggestions.

---

## 5. End-to-End 10-Fixture QA & Visual Verification

- Created [backend/tests/test_figure_pipeline_e2e_qa.py](file:///home/anur4gsharma/college/CP/FODS/backend/tests/test_figure_pipeline_e2e_qa.py) covering all 10 mandatory fixtures (single architecture, 2-section, 4-figure anti-bundling, 8-figure sequential + reorder, wide landscape, portrait JPEG, multi-panel `(A)/(B)` chart, benchmark line/SVG chart, long caption, mixed PNG/JPG/WebP).
- Visually verified `docs/generated_verification/figure_qa_visual.pdf` (single-column Fig. 1, Fig. 2 + `booktabs` `TABLE I`, and full-width two-panel Fig. 3 `(A)/(B)` spanning both columns).
