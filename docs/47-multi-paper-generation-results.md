# 47 — Multi-Paper Generation Campaign Results

**Live Endpoint Tested:** `https://resbud-api.onrender.com` (Baseline Commit `d504ca2`)  
**Generator Harness:** [`test_assets/run_campaign_live.py`](file:///home/anur4gsharma/college/CP/FODS/test_assets/run_campaign_live.py)  
**Deep Audit Script:** [`test_assets/audit_campaign_outputs.py`](file:///home/anur4gsharma/college/CP/FODS/test_assets/audit_campaign_outputs.py)  
**Machine-Readable Evidence:** [`campaign_summary.json`](file:///home/anur4gsharma/college/CP/FODS/test_assets/campaign_outputs/campaign_summary.json), [`deep_audit_report.json`](file:///home/anur4gsharma/college/CP/FODS/test_assets/campaign_outputs/deep_audit_report.json)

---

## 1. Executive Summary

All **8 diverse research-paper fixtures** (`paper_1` through `paper_8`) completed sequential end-to-end generation against the deployed Render backend (`gemini` / `gemini-3.1-flash-lite`) with `completion_status: "completed"`, zero HTTP errors, zero dropped sections, and **100% DOCX + PDF export success** (including optional layout overrides and review-notes appendix toggles).

* **Generation Success Rate:** `8 / 8` (`100%`)
* **DOCX Export Success Rate:** `11 / 11` requests (`8` primary + `paper_1_single_col` + `paper_3_two_col` + `paper_6_no_notes`, all HTTP `200`, valid `PK` ZIP archives)
* **PDF Export Success Rate:** `11 / 11` requests (`100%`, all HTTP `200`, valid `%PDF` headers)
* **Figure Embedding:** `18 / 18` user-supplied figures (PNG, JPG, WebP across papers 1, 2, 4, 5, 7, 8) were assigned contextually, referenced in prose, and embedded in exported DOCX media containers (`word/media/image*.jpg`).
* **Native OMML Equations:** `112` `<m:oMath>` elements and `22` `<m:oMathPara>` display blocks verified across the 8 primary DOCX artifacts.

> [!NOTE]
> Live generation metrics in Section 2 were recorded against `https://resbud-api.onrender.com` (pre-fix commit `d504ca2`). Post-fix local backend re-exports verifying remediation of DEF-004, DEF-005, DEF-006, and DEF-012 are documented in Section 5.

---

## 2. Live 8-Paper Campaign Matrix

| Paper | Discipline / Workflow | Template & Layout | Citation Style | Authors | Duration | Words (Gen / Target) | Sections | Figs (Supplied / Embedded) | OMML (`oMath` / `oMathPara`) | DOCX Size | PDF Size (Pages) |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Paper 1** | Computer Vision / AI (Pose Posture) | `ieee_conference` (`two_column_academic`) | `ieee` | 5 | 86.65 s | 2441 / 2500 (97.6%) | 6 | 3 / 3 | 6 / 0 | 193,117 B | 265,460 B (5 p) |
| **Paper 2** | IR / RAG (Sparse, Dense, RRF; TXT input) | `ieee_conference` (`two_column_academic`) | `ieee` | 1 | 31.66 s | 2541 / 2500 (101.6%) | 6 | 2 / 2 | 19 / 2 | 160,110 B | 263,329 B (4 p) |
| **Paper 3** | Software Eng. (Local-First SQLite; DOCX input) | `default` (`single_column`) | `apa_7` | 2 | 37.08 s | 2051 / 2000 (102.6%) | 6 | 0 / 0 | 7 / 4 | 44,301 B | 38,694 B (5 p) |
| **Paper 4** | Machine Learning (Imbalanced Classification) | `ieee_conference` (`two_column_academic`) | `ieee` | 3 | 20.55 s | 2472 / 2500 (98.9%) | 6 | 3 / 3 | 17 / 12 | 242,347 B | 377,809 B (5 p) |
| **Paper 5** | Distributed Systems (OCC Job Queues) | `default` (`two_column_academic`) | `ieee` | 8 | 42.25 s | 3335 / 3500 (95.3%) | 7 | 2 / 2 | 30 / 0 | 153,446 B | 258,851 B (6 p) |
| **Paper 6** | Edge Vision (Incomplete / `not_collected`) | `default` (`single_column`) | `user_supplied` | 2 | 12.54 s | 1306 / 1200 (108.8%) | 5 | 0 / 0 | 3 / 2 | 41,299 B | 16,775 B (3 p) |
| **Paper 7** | Edge Multimodal (Image-First, 6 figs PNG/JPG/WebP) | `ieee_conference` (`two_column_academic`) | `ieee` | 2 | 13.50 s | 1988 / 2000 (99.4%) | 6 | 6 / 6 | 12 / 2 | 301,268 B | 461,596 B (5 p) |
| **Paper 8** | Mixed-Source (TXT+DOCX+PDF, 20 refs, conflict) | `ieee_conference` (`two_column_academic`) | `ieee` | 4 | 20.95 s | 2791 / 3000 (93.0%) | 6 | 2 / 2 | 18 / 2 | 151,488 B | 229,239 B (5 p) |

---

## 3. Section Word Distribution & Workflow Observations

| Paper | Abstract Words | Body Section Breakdown (`words_per_section`) | Key Workflow Finding |
|---|---:|---|---|
| **Paper 1** | 198 | Intro 431, RW 350, Method 430, Exp Results 390, Discussion 438, Conclusion 206 | 5 authors & multi-affiliation header rendered; 2 raw `$...$` tokens leaked from unescaped `\t` in `\theta` (**DEF-012**); `?layout=single_column` export ignored (**DEF-004**). |
| **Paper 2** | 175 | Intro 447, RW 351, Method 454, Results 527, Discussion 419, Conclusion 183 | Synthetic benchmark status disclosed in limitations & abstract; 1 orphaned ref (`ref_robertson2009`). |
| **Paper 3** | 199 | Intro 293, RW 212, Method 479, Results 347, Discussion 390, Conclusion 153 | APA 7th requested, but Render pre-fix code coerced citations to IEEE (`[3]`, `apa_cites_count=0`, **DEF-007**); `two_column_academic` export switched cleanly (`39,299 B` PDF, 4 pages). |
| **Paper 4** | 175 | Intro 400, RW 376, Method 470, Results 426, Discussion 463, Conclusion 192 | All 3 graphs placed inside `Results`; visual inspection (`docx_lo_page-3.png`, `pdf_page-3.png`) exposed DOCX table overflow, equation clipping, and orphan post-equation punctuation (**DEF-005**, **DEF-006**). |
| **Paper 5** | 166 | Intro 518, RW 449, Sys Arch 427, Method 555, Results 443, Discussion 550, Conclusion 248 | Custom 7-section layout with 8 authors and long snake/camel code identifiers rendered without truncation or XML errors. |
| **Paper 6** | 162 | Intro 254, Method 415 (`needs_input`), Results 189 (`needs_input`), Limitations 193, Conclusion 101 | Zero fabricated results: `results_status: not_collected` triggered `MISSING_RESULTS` and preserved honest uncollected notices; `pdf_page-2.png` revealed inline `###` & paragraph-bolding leak (**DEF-006**). |
| **Paper 7** | 178 | Intro 343, Sys Arch 286, Method 400, Results 313, Discussion 344, Conclusion 141 | Image-first input (6 images across PNG/JPG/WebP): AI placed architecture diagram + screenshot in `system_architecture`, flowchart in `methodology`, and 3 performance charts in `results` (`12` in-text figure mentions). |
| **Paper 8** | 166 | Intro 407, RW 406, Method 519, Results 447, Discussion 581, Conclusion 283 | Mixed TXT/DOCX/PDF synthesis caught `INPUT_CONFLICT`, but planner `ref_ids[:4]` caused 17 orphaned refs and 37 `REFERENCE_INCOMPLETE` warnings (**DEF-007**). |

---

## 4. Document Ingestion & Failure Boundary Results

### 4.1 Live Backend Extraction (`POST /api/v1/documents/extract`)
* `paper2_rag_dossier.txt`: `200 OK`
* `paper3_local_first_persistence.docx` and [`ASEP 2 RP.docx`](file:///home/anur4gsharma/college/CP/FODS/format_specifier_papers/ASEP%202%20RP.docx): `200 OK`
* `paper8_benchmark_report.pdf` (`932` chars) and [`resbud-sarkarsetu.pdf`](file:///home/anur4gsharma/college/CP/FODS/format_specifier_papers/resbud-sarkarsetu.pdf) (`21,662` chars): `200 OK`
* `PNG`, `JPG`, `WEBP` figures: `200 OK` (OCR/caption pipeline)
* Edge-case files (`empty.txt`, `corrupted.docx`, `corrupted.pdf`, `not_a_pdf.pdf`, `corrupted.png`): `400 INVALID_REQUEST`
* Malformed JSON request to multipart `/documents/extract`: `400 INVALID_REQUEST`

### 4.2 Client-Side Importer (`SourceDocumentImporter` + `DocumentProjectExtractor`)
* **Pre-fix:** TXT, DOCX, PNG, JPG, WEBP succeeded; edge cases (`empty.txt`, `corrupted.*`, `oversized.txt`) were properly rejected; `paper8_benchmark_report.pdf` failed (`/ASCII85Decode /FlateDecode` unsupported) and `resbud-sarkarsetu.pdf` tripped the `50,000`-char limit from scanning binary image XObject streams (**DEF-002**).
* **Post-fix (`campaign_regression_test.dart`):** Both `paper8_benchmark_report.pdf` (full text including `"Technical Appendix"` and `"88.5%"`) and `resbud-sarkarsetu.pdf` extract cleanly within limits.

### 4.3 Live API Auth & Error Boundaries (`https://resbud-api.onrender.com`)
* Expired JWT -> `401`
* Invalid/malformed JWT -> `401`
* Empty generation payload -> `422`
* Oversight >4 MB body -> `413 INPUT_TOO_LARGE`
* Malformed DOCX export payload -> `422`

### 4.4 Android 17 Emulator (`Medium_Phone_API_37.0`) End-to-End Persistence
Verified live on `emulator-5554` (screenshots in [`docs/screenshots/campaign/`](file:///home/anur4gsharma/college/CP/FODS/docs/screenshots/campaign)):
1. Configured live JWT bearer session and verified green backend health probe.
2. Imported `paper2_rag_dossier.txt` via Android DocumentsUI file picker and generated `Hybrid_Retrieval_QA_Test` live over HTTPS.
3. Saved manuscript locally in SQLite v3; force-stopped app (`am force-stop`), relaunched cold, and confirmed project + manuscript persistence.
4. Verified in-app DOCX Viewer, PDF Viewer, Manuscript Editor, Android MediaStore `Downloads/` exports (`resbud-hybrid-retrieval-qa-test.docx` 46 KB, `.pdf` 63 KB), Version History (`v1` -> `v2` -> `v3` -> restore `v1` as `v4`), Duplicate (`(Copy)`), and Delete confirmation.

---

## 5. Post-Fix Local Export Verification

Re-running the fixed backend exporters locally (`test_assets/campaign_outputs/post_fix/`) on saved manuscripts verified:
* **`paper_1` Layout Override (DEF-004):** `two_column_academic` (`193,170 B` DOCX / `348,470 B` PDF, 5 pages) vs explicit `layout="single_column"` (`191,549 B` DOCX / `347,786 B` PDF, **7 pages**), plus unit assertion checking XML `<w:cols w:num="1"/>`.
* **`paper_4` Tables & Punctuation (DEF-005 / DEF-006):** 5-column evaluation table in DOCX (`post_fix/paper_4/docx_lo_page-3.png`) now fits cleanly inside column margins via `tblLayout="fixed"` and proportional column widths; orphan leading `.` and `,` after display equations removed in both DOCX and ReportLab PDF (`rl_page-3.png`). Note: wide OMML display integrals/sums (`Eq. 4–5`) still clip visually at the right edge in LibreOffice Writer's 2-column cell, whereas ReportLab renders them unclipped.
* **`paper_6` Headings (DEF-006):** `post_fix/paper_6/pdf_page-2.png` confirms inline `###` markers split onto proper bold `2.1`, `2.2`, `2.3`, `3.1` subheadings with normal prose weight.
* **Note on saved `paper_1` `$` tokens:** Two inline `$...$` expressions already stored in the pre-fix Render `paper_1/generation_response.json` still left 4 `$` characters in the PDF text stream; new payloads containing unescaped `\t` (`\theta`, `\tau`, `\text`, etc.) are repaired before whitespace normalization in `editorial_notes.py` and verified in `test_docx_export_api.py`.
