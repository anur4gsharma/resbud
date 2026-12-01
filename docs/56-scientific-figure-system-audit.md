# Forensic Audit: Resbud Scientific Figure, Chart & Image Pipeline

**Golden Visual Reference:** `2607.01904v3.pdf` (*AI Writes Faster Than Humans Can Review: A Longitudinal Study of an Enterprise "2x" Mandate*)  
**Audit Scope:** Image import, decoding, canonical metadata, persistence, auto-planning, placement review, manuscript planner, LLM output schemas, DOCX/PDF/Flutter rendering, and end-to-end figure tests.

---

## 1. End-to-End Pipeline Inventory

| Stage | Current Implementation | Status / Findings |
| --- | --- | --- |
| **Upload & Import** | [`_pickFigureImage`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/project_input/project_input_page.dart#L3813-L3901), [`_insertImageIntoSection`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/paper_editor/paper_editor_page.dart#L820-L877) | Assigns display-coupled IDs (`fig_1`, `fig_<ts>`), leaves pixel `width: 0, height: 0` unmeasured, and duplicates caption formats (`Figure N:` vs `Figure:`). |
| **Canonical Model** | [`StructuredFigure`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/domain/models.py#L222-L244), [`ProjectFigure`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/data/project_figure.dart#L22-L69) | Missing canonical fields (`asset_id`, `original_filename`, `image_dimensions`, `original_asset_reference`, `alt_text`, `placement_priority`, `figure_group_id`, `panel_label`, `source_provenance`, `approval_status`, `placement_anchor_id`). `toStructuredFigureMap()` conflates `altText` with semantic `description`. |
| **Persistence** | [`LocalProjectRepository`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/data/local_project_repository.dart#L483-L558), [`ProjectImageStorage`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/data/project_image_storage.dart#L9-L255) | Dual-write file + SQLite `project_image_blobs` works for basic save, but `figure_export_resolver.dart` only looks up `listProjectFigures(projectId)` and does not fall back to `paper.figures` data URIs or re-sync after editor reordering/deletion. |
| **Mobile Figure UI** | [`project_input_page.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/project_input/project_input_page.dart#L3903-L4260), [`ResbudFigureSection`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/shared/widgets/resbud_figure_card.dart#L8-L331), [`FigureManagerSheet`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/paper_editor/figure_manager_sheet.dart#L10-L250) | Duplicate figure card implementations; missing separate `alt_text`, `priority`, `anchor`, full-res preview dialog, and restore-from-project flow. Auto-plan mutates state in-place with no structured review/approve plan UI. |
| **Analysis & Auto-Plan** | [`figure_analyzer.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/figure_analyzer.py), [`figure_planner.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/figure_planner.py) | Filename/keyword matching only; no actual pixel/dimension/aspect-ratio/DPI/readability/border-whitespace inspection; `plan_figure_placements` hardcodes `Fig. {N}. ` period captions even for `ieeetran_research_article`. |
| **Placement & Anchors** | [`figure_distributor.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/figure_distributor.py) | No structured `FigureAnchorNode` / `<!-- FIG_ANCHOR: FIG-... -->` resolution pass; relies on raw `![caption](id)` tags or naive `stride` paragraph injection. |
| **Image Processing** | [`image_processor.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/image_processor.py#L45-L140) | Hardcoded `160 DPI` formula (`max(120.0, orig_w * 72 / 160)`) shrinks crisp diagrams to `120 pt`; unconditionally converts PNG/WebP line art and Matplotlib plots into lossy JPEG (`quality=92`); no excessive whitespace trimming. |
| **Chart Generation** | [`chart_generator.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/chart_generator.py#L25-L123) | Uses `Times New Roman` inside plots instead of sans-serif; draws bold internal plot title duplicating the caption; lacks grayscale-safe markers/linestyles/hatches, multi-series data, multi-panel `(A)/(B)` support, and vector/SVG export. |
| **DOCX / PDF / Viewer** | [`markdown_renderer.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/markdown_renderer.py#L1699-L1764), [`docx_export.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/docx_export.py#L1486-L1520), [`ieeetran_pdf.py`](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/ieeetran_pdf.py), [`docx_document_canvas.dart`](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/docx_viewer/docx_document_canvas.dart#L2241-L2320) | Restrictive arbitrary height caps (`230 pt` / `220 pt`); two-column DOCX does not break out `full_width` figures into a 1-column spanning section; Flutter preview ignores `column_span` width hints and relies on raw `fig_N` fallback. |

---

## 2. Root Causes of Visual & Structural Defects

1. **Unstable Display-Number Identity (`fig_1`):** Creating figures with `id: 'fig_$figNumber'` couples identity to initial upload order. Reordering, inserting in the editor, or deleting breaks markdown links and causes duplicate or stale numbers.
2. **Lossy JPEG Re-encoding & `120 pt` Floor (`image_processor.py`):** Converting crisp diagrams, screenshots, and 300 DPI Matplotlib PNGs to JPEG introduces compression artifacts around axis labels and lines, while `orig_w * 72 / 160` renders `300 px` diagrams at `135 pt` (leaving huge margins inside a `251 pt` column).
3. **Excessive Image Margins & Unchecked DPI:** Uploaded plots and screenshots with large white borders retain dead space around axes, shrinking the readable plot area inside narrow `251 pt` IEEEtran columns.
4. **Detached Anchor & Section Placement:** Without structured `FigureAnchorNode` resolution (`FIG-XXXXX`), LLM prose can reference arbitrary `"Figure 2"` text or leave unanchored figures to be appended in bulk or placed away from their discussion paragraph.
5. **Dual-Format Caption Drift:** `figure_planner.py` writes `Fig. N. ...` while `ieeetran_research_article` requires `Fig. N: ...` in `10 pt` regular serif, and `docx_export.py` legacy fallback still writes italic `9.5 pt` captions.
6. **Chart Styling Mismatch vs. `2607.01904v3.pdf`:** `2607.01904v3.pdf` figures (e.g., Page 3 Fig. 1, Page 8 Figs. 5–7, Page 19 Fig. 15) use clean white backgrounds, sans-serif (`OpenSans` / `DejaVu Sans`) `7–8 pt` labels, hidden top/right spines, restrained colors + distinct line/marker styles, and no redundant bold title inside the plot frame.
7. **Incomplete Two-Column Full-Width DOCX Span:** While `ieeetran_pdf.py` supports `SpanTop` two-column `figure*` frames, two-column `docx_export.py` currently renders all figures inside the continuous 2-column section, constraining wide `full_width` diagrams to a single `251 pt` column.

---

## 3. Target Architecture

```text
Research Input / Upload / Project Restore
  → Durable Asset Storage (SQLite BLOB + FileSystem, SHA-256 asset_id)
  → Pixel & Quality Inspection (dimensions, aspect ratio, whitespace trim, DPI check)
  → Canonical Figure Model (FIG-XXXXX stable ID, provenance, alt_text, group/panel)
  → Multimodal Semantic Analysis & Structured Placement Plan
  → Mobile-First Review & Approval UI (edit caption/alt/section/anchor/width, preview, approve/reject)
  → Manuscript Generation with Structured Anchor Nodes (<!-- FIG_ANCHOR: FIG-XXXXX -->)
  → Global Figure Registry & Anchor Resolver (sequential Fig. 1..N, in-text "Fig. N"/"Figure N" sync)
  → Precision Rendering (300 DPI lossless PNG / vector PDF charts, 1-col & 2-col figure* span, DOCX + PDF + Flutter Preview)
  → End-to-End Verification (10 fixtures + visual comparison vs. 2607.01904v3.pdf pp. 3, 8, 19)
```
