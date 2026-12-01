# IEEEtran Two-Column Research Paper Implementation (`ieeetran_research_article`)

**Reference Fixture:** `2607.01904v3.pdf`  
**Forensic Audit:** [docs/54-ieeetran-reference-format-analysis.md](file:///home/anur4gsharma/college/CP/FODS/docs/54-ieeetran-reference-format-analysis.md)  
**Template ID:** `ieeetran_research_article`  
**Display Name:** `IEEEtran Two-Column Research Paper`  
**Category:** `Academic Research`

---

## 1. Template Registration & Non-Breaking Isolation

- Registered `IEEETRAN_RESEARCH_ARTICLE_CONFIG` in [backend/src/resbud_api/templates/ieeetran_research_article.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/templates/ieeetran_research_article.py) and [backend/src/resbud_api/templates/registry.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/templates/registry.py).
- Preserved `default` (`Standard Academic Research Paper`), `generic_academic`, and `ieee_conference` (`IEEE Conference Paper`) unchanged; existing manuscripts are never auto-migrated.
- Updated `HeadingStyleConfig.level_3_numbering` in [backend/src/resbud_api/templates/base.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/templates/base.py) to support `"lowercase_paren"` (`a) Heading:`).

---

## 2. Domain Models, Contracts, and Pipeline Integration

- **Domain models** ([backend/src/resbud_api/domain/models.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/domain/models.py)):
  - Added optional `AuthorMetadata.author_footnote` (first-page author notes without fabricating metadata).
  - Added `PreprintOverlay` (`enabled: bool = False`, `arxiv_id`, `version`, `subject_classification`, `submission_date`).
  - Added `PublicationStatements` (`data_availability`, `supplementary_material`, `funding`, `conflict_of_interest`, `acknowledgments`).
  - Added optional `include_index_terms`, `preprint_overlay`, and `publication_statements` on `PaperPreferences` and `PaperDraft`.
- **Contracts & Schemas:** Synchronized [contracts/paper-draft.schema.json](file:///home/anur4gsharma/college/CP/FODS/contracts/paper-draft.schema.json), [contracts/generation-request.schema.json](file:///home/anur4gsharma/college/CP/FODS/contracts/generation-request.schema.json), [contracts/openapi.yaml](file:///home/anur4gsharma/college/CP/FODS/contracts/openapi.yaml), and their `docs/` mirrors.
- **Generation & Assets:**
  - Propagated new optional metadata fields in [backend/src/resbud_api/services/generation.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/generation.py) and [backend/src/resbud_api/services/long_form_engine.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/long_form_engine.py).
  - Updated [backend/src/resbud_api/services/figure_distributor.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/figure_distributor.py) to format `ieeetran_research_article` captions as `Fig. {N}: {Caption}` while retaining `Fig. {N}. {Caption}` for `ieee_conference`.
  - Fixed [backend/src/resbud_api/services/equation_engine.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/equation_engine.py) (`IN_TEXT_EQ_REF_RE`) so bracketed IEEE numeric citations `[1]`, `[2]` are never rewritten into parenthesized equation references `(1)`, `(2)`.
  - Added `format_ieee_reference_segments` in [backend/src/resbud_api/services/reference_engine.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/reference_engine.py) to italicize venue/journal/preprint titles in both DOCX and PDF.

---

## 3. DOCX, PDF, and Flutter Preview Rendering

- **Shared Markdown AST & Block Renderers** ([backend/src/resbud_api/services/markdown_renderer.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/markdown_renderer.py)):
  - Added markdown footnote parsing (`[^id]` inline markers + `[^id]: ...` definitions via `extract_markdown_footnotes`).
  - Added smart H2/H3 detection (`##` -> `A. Title`, `###` -> `a) Run-in:` when `##` is present; preserving `###` -> `level=2` when `##` is absent).
  - Added `booktabs`-style table rendering (`0.8 pt` top/bottom rules, `0.5 pt` header midrule, zero vertical borders, right-aligned numeric columns, `9 pt` text).
  - Added multiline aligned equation splitting for both DOCX OMML and ReportLab Computer Modern (`cm` mathtext fontset) PDF output.
  - Updated `w:tblGrid` (`w:gridCol`) widths alongside `w:tcW` so LibreOffice Writer and Microsoft Word honor asymmetric equation and table column widths without clipping.
- **DOCX Exporter** ([backend/src/resbud_api/services/docx_export.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/docx_export.py) & [backend/src/resbud_api/services/docx_footnotes.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/docx_footnotes.py)):
  - US Letter (`8.5 x 11.0 in`), margins (`0.72 in` top, `0.75 in` bottom, `0.68 in` L/R), continuous 2-column section (`w:num="2"`, `w:space="240"` twips = `12 pt` gutter).
  - Regular-weight `24 pt` centered title (built-in `Title` bottom border stripped), inline `11 pt` authors with `*`, `†`, `‡` markers, grouped `10 pt` affiliations, Column-1 `9 pt` bold `Abstract—`, centered `10 pt / 8 pt` small-caps H1/References/Appendices via `to_small_caps_source` + `<w:smallCaps/>`, native `word/footnotes.xml` with unruled separator, first-page author footnotes in `first_page_footer`, and optional Page 1 vertical arXiv stamp.
- **PDF Exporter** ([backend/src/resbud_api/services/ieeetran_pdf.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/ieeetran_pdf.py) & [backend/src/resbud_api/services/pdf_export.py](file:///home/anur4gsharma/college/CP/FODS/backend/src/resbud_api/services/pdf_export.py)):
  - Pure-Python two-pass ReportLab renderer (`612 x 792 pt`, `48.96 pt` L/R, `52 pt` top, `54 pt` bottom, `11.96 pt` gutter, `251.06 pt` equal columns, centered `10 pt` page number at `y = 35.12 pt`).
  - Dynamic `SpanTop` page templates for full-width spanning figures and wide tables (`>= 6` cols).
  - Two-pass column-bottom reservation and drawing for unruled `8 pt` footnotes (both Page 1 author notes and body `[^n]` footnotes).
  - Embedded `Times New Roman` TrueType family (`TimesNewRomanPSMT`, `-BoldMT`, `-ItalicMT`, `-BoldItalicMT`) and Matplotlib Computer Modern (`cm`) math rendering.
- **Flutter UI & Preview:**
  - Updated [mobile/lib/features/generation/generation_models.dart](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/generation/generation_models.dart), [mobile/lib/features/project_input/project_input_page.dart](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/project_input/project_input_page.dart), [mobile/lib/data/local_project_repository.dart](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/data/local_project_repository.dart), [mobile/lib/main.dart](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/main.dart), and [mobile/lib/features/docx_viewer/docx_document_canvas.dart](file:///home/anur4gsharma/college/CP/FODS/mobile/lib/features/docx_viewer/docx_document_canvas.dart).

---

## 4. Measured Parity & LibreOffice Notes

Verified on the generated acceptance artifacts in `docs/generated_verification/` (`ieeetran_research_article.docx`, `ieeetran_research_article_reportlab.pdf`, `ieeetran_research_article_libreoffice.pdf`, `ieeetran_research_article_stamped.pdf`):

| Measurement | Reference (`2607.01904v3.pdf`) | Generated ReportLab PDF | Status |
| --- | --- | --- | --- |
| **Page Size** | `612 x 792 pt` (US Letter) | `612 x 792 pt` (US Letter) | Exact match |
| **Side Margins / Gutter** | `48.96 pt` / `11.96 pt` | `48.96 pt` / `11.96 pt` | Exact match |
| **Column Width** | `251.06 pt` | `251.06 pt` | Exact match |
| **Title Size & Weight** | `23.91 pt` Regular | `24.0 pt` Regular | Match |
| **Author / Affiliation Size** | `10.96 pt` / `9.96 pt` | `11.0 pt` / `10.0 pt` | Match |
| **Abstract Placement & Size** | Column 1, `8.97 pt` Bold | Column 1, `9.0 pt` Bold | Match |
| **H1 / References / Appendix** | `9.96 / 7.97 pt` Small Caps | `10.0 / 8.0 pt` Small Caps | Match |
| **Body Text / Leading / Indent** | `9.96 pt` / `11.96 pt` / `9.97 pt` | `10.0 pt` / `12.0 pt` / `10.0 pt` | Match |
| **References / Footnotes** | `8.97 pt` (`19.92 pt` hang) / `7.97 pt` | `9.0 pt` (`20.0 pt` hang) / `8.0 pt` | Match |
| **Page Number Baseline** | `y = 35.12 pt` (`9.96 pt`) | `y = 35.12 pt` (`10.0 pt`) | Match |

**LibreOffice Writer differences observed & mitigated:**
1. Word's default `Title` style carries an implicit bottom border in LibreOffice; fixed by clearing `w:pBdr` and styling the title with `Normal`.
2. Setting `Pt(12.0)` fixed exact line spacing on `Normal` caused LibreOffice to clip inline images and OMML formulas vertically; fixed by keeping `Normal` at `1.15` proportional spacing and applying `Pt(12.0)` only to prose paragraphs.
3. LibreOffice honors `<w:tblGrid><w:gridCol/></w:tblGrid>` over `<w:tcW>` for fixed-layout tables; updating `w:gridCol` eliminated horizontal OMML clipping in 2-column equation tables.
4. LibreOffice draws a short footnote separator rule for `word/footnotes.xml` even when `separator` is empty; first-page author notes are placed cleanly in `first_page_footer` while body footnotes reside in `word/footnotes.xml`.
