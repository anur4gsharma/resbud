# 48 — Manuscript Quality, Integrity, Equations & Visual Export Evaluation

**Audit Scope:** All 8 live manuscripts generated against `https://resbud-api.onrender.com` (pre-fix commit `d504ca2`) + post-fix local backend re-exports  
**Audit Scripts:** [`test_assets/audit_campaign_outputs.py`](file:///home/anur4gsharma/college/CP/FODS/test_assets/audit_campaign_outputs.py)  
**Machine-Readable Evidence:** [`deep_audit_report.json`](file:///home/anur4gsharma/college/CP/FODS/test_assets/campaign_outputs/deep_audit_report.json)

---

## 1. Per-Paper Structural & Quality Evaluation

All 8 manuscripts achieved `completion_status: "completed"`, zero duplicated paragraphs (`duplicate_paragraphs: 0`), zero leaked prompt/system markers (`prompt_leaks: []`), zero invented DOIs (`invented_dois: []`), and zero raw markdown image leaks (`raw_md_image_leaks: 0`) in DOCX/PDF exports.

| Paper | Word Adherence | Dup Paras | Prompt Leaks | Placeholder Hits | Supplied Refs | Cited Nums | Orphan Refs | Figs Assigned | OMML `oMath` / `oMathPara` | `$` Leaks (PDF/DOCX) | Overall Readiness |
|---|---|---:|---|---|---|---|---|---:|---:|---:|---|
| **Paper 1** | 2441 / 2500 (97.6%) | 0 | 0 | 0 | 4 | `[1..4]` | 0 | 3 / 3 | 6 / 0 | 2 pairs | Strong structure; 2 `$` leaks from `\t` in `\theta` (DEF-012) |
| **Paper 2** | 2541 / 2500 (101.6%) | 0 | 0 | 0 | 4 | `[2, 3, 4]` | 1 (`ref_robertson2009`) | 2 / 2 | 19 / 2 | 0 | High quality; synthetic benchmark clearly disclosed |
| **Paper 3** | 2051 / 2000 (102.6%) | 0 | 0 | 0 | 3 | `[3]` | 2 (`chis2021`, `hipp2020`) | 0 / 0 | 7 / 4 | 0 | Content strong, but `apa_7` rendered as IEEE `[3]` on pre-fix backend (DEF-007) |
| **Paper 4** | 2472 / 2500 (98.9%) | 0 | 0 | 0 | 5 | `[]` | 5 (all) | 3 / 3 | 17 / 12 | 0 | Figures in `Results` & math depth strong; pre-fix DOCX table/eq overflow (DEF-005) & post-eq punctuation (DEF-006) |
| **Paper 5** | 3335 / 3500 (95.3%) | 0 | 0 | 0 | 3 | `[1, 2, 3]` | 0 | 2 / 2 | 30 / 0 | 0 | High technical depth across 7 sections and 8 authors |
| **Paper 6** | 1306 / 1200 (108.8%) | 0 | 0 | 0 | 0 | `[]` | 0 | 0 / 0 | 3 / 2 | 0 | **Exemplary research integrity** (`results_status: not_collected` preserved in `needs_input` state); pre-fix inline `###` leak (DEF-006) |
| **Paper 7** | 1988 / 2000 (99.4%) | 0 | 0 | 0 | 2 | `[2]` | 1 (`ref_shi2016`) | 6 / 6 | 12 / 2 | 0 | **Image-first placement passed 6/6** across PNG/JPG/WebP & 3 distinct sections |
| **Paper 8** | 2791 / 3000 (93.0%) | 0 | 0 | 0 | 20 | `[2, 3, 4]` | 17 | 2 / 2 | 18 / 2 | 0 | Caught `INPUT_CONFLICT`, but `ref_ids[:4]` caused 17 orphans & 37 `REFERENCE_INCOMPLETE` warnings (DEF-007) |

---

## 2. Research Integrity & Hallucination Audit

1. **Unconducted Experiment Safeguard (`Paper 6`):**
   * Supplied brief marked `results_status: "not_collected"` and supplied no measured metrics.
   * **Observed:** `methodology` and `results` sections remained in `state: "needs_input"`; backend emitted `MISSING_DATASET_DETAILS`, `MISSING_RESULTS`, `CITATION_NEEDED`, and `GENERAL_REVIEW` noting budget reallocation to Methodology and Theoretical Discussion. **Zero fabricated accuracy, F1, latency, or p-values appeared.**
2. **Synthetic Benchmark Attribution (`Paper 2`, `Paper 4`):**
   * Both fixtures explicitly labeled simulated evaluation tables as synthetic; both generated manuscripts preserved synthetic disclosures in `evidence_restrictions`, abstract, and results narrative.
3. **Conflict Detection (`Paper 4`, `Paper 8`):**
   * Paper 8 (`1200` vs `1850` jobs/s across `paper8_notes.txt` and `paper8_methodology.docx`/`pdf`) triggered `INPUT_CONFLICT` during `/api/v1/generations`. However, `/api/v1/analyze` did not flag this cross-file conflict beforehand (logged as **DEF-011**).
4. **False-Positive Numeric Warning (`CLAIM_NEEDS_REVIEW`):**
   * All 8 papers emitted a generic `CLAIM_NEEDS_REVIEW` warning. In Papers 1–7 this stemmed either from bibliographic years (`2009`, `2020`, `2021`) not being indexed as supplied evidence or mathematical set bounds (`0` in `{0, 1}`). Adding supplied reference fields (`text`, `raw_text`, `title`, `venue`, `year`) to the numeric grounder in `academic_quality_validator.py` and `evaluator.py` eliminated the APA 7th false-positive regression.

---

## 3. Contextual Figure Placement & Multi-Format Media Verification

* **Paper 1 (5 authors, 3 figures):** `fig_1` (`architecture_diagram`, `full_width` -> `methodology`), `fig_2` (`screenshot`, `column_width` -> `methodology`), `fig_3` (`experimental_result`, `column_width` -> `experimental_results`). All 3 embedded (`word/media/image1..3.jpg`).
* **Paper 7 (Image-First, 6 figures: PNG, JPG, WebP):** `fig_1` (`full_width`) + `fig_5` (`column_width`) -> `system_architecture`; `fig_2` (`flowchart`) -> `methodology`; `fig_3`, `fig_4`, `fig_6` (benchmark charts) -> `results`. All 6 placed in sections matching their visual role and mentioned `12` times in body prose.
* **Minor fixture observation:** Source PNG `test_assets/campaign_fixtures/figures/p4_confusion_matrix.png` had its Matplotlib y-axis label (`"True"`) slightly clipped at the left image border prior to upload (visible in `paper_4` renders; caused by the fixture script's `tight_layout`, not the Resbud backend).

---

## 4. Native OMML Equation Verification

* Inspecting `word/document.xml` inside all 8 DOCX archives verified native Office Math Markup Language (`http://schemas.openxmlformats.org/officeDocument/2006/math`) elements:
  * **Paper 1:** `6` `<m:oMath>`, `1` superscript, `6` subscripts.
  * **Paper 2:** `19` `<m:oMath>`, `2` `<m:oMathPara>`, `2` superscripts, `14` subscripts.
  * **Paper 3:** `7` `<m:oMath>`, `4` `<m:oMathPara>`, `1` fraction, `6` subscripts.
  * **Paper 4:** `17` `<m:oMath>`, `12` `<m:oMathPara>`, `5` fractions, `3` superscripts, `14` subscripts.
  * **Paper 5:** `30` `<m:oMath>`, `4` superscripts, `34` subscripts.
  * **Paper 6:** `3` `<m:oMath>`, `2` `<m:oMathPara>`, `1` fraction.
  * **Paper 7:** `12` `<m:oMath>`, `2` `<m:oMathPara>`, `1` fraction, `2` subscripts.
  * **Paper 8:** `18` `<m:oMath>`, `2` `<m:oMathPara>`, `36` subscripts.
* **Post-fix JSON Control-Character Math Repair (DEF-012):** Extracting a shared `repair_latex_control_chars` helper in `math_omml.py` and invoking it before whitespace normalization in `editorial_notes.py` prevents `\t`/`\f`/`\x08`/`\r` inside LaTeX tokens (`\theta`, `\tau`, `\frac`, `\beta`, `\rho`) from collapsing into space characters prior to OMML conversion (verified in `test_docx_fixed_layout_tables_post_equation_period_inline_headings_and_tab_math_repair`).

---

## 5. Visual PDF & LibreOffice DOCX Inspection Summary

Visual page renders via LibreOffice Writer + `pdftoppm` and ReportLab + `pdftoppm`:
* **Pre-fix visual defects found:**
  1. `paper_4/docx_lo_page-3.png`: 5-column evaluation table overflowed right page margin; long OMML integrals/sums clipped; stray `, where...` / `. under...` appeared on lines below display equations.
  2. `paper_6/pdf_page-2.png`: mid-paragraph `### 2.1 System Architecture...` caused the entire surrounding paragraph to render bold with literal `###` tokens visible.
* **Post-fix visual verification (`test_assets/campaign_outputs/post_fix/`):**
  1. [`post_fix/paper_4/docx_lo_page-3.png`](file:///home/anur4gsharma/college/CP/FODS/test_assets/campaign_outputs/post_fix/paper_4/docx_lo_page-3.png): 5-column table now stays cleanly within the `3.25 in` column margin (`tblLayout="fixed"` + proportional widths); orphan leading periods/commas after Equations (5) and (6) removed. *(Note: wide multi-term OMML expressions Eq. 4 & Eq. 5 still clip horizontally in LibreOffice Writer's 2-column cell because Writer does not wrap `<m:oMath>` horizontally.)*
  2. [`post_fix/paper_4/rl_page-3.png`](file:///home/anur4gsharma/college/CP/FODS/test_assets/campaign_outputs/post_fix/paper_4/rl_page-3.png): ReportLab renders Equations (4)–(6) in full without clipping, orphan punctuation is eliminated, and table body columns fit proportionally (`ROC-AUC` wraps `C` onto line 2 inside narrow header).
  3. [`post_fix/paper_6/pdf_page-2.png`](file:///home/anur4gsharma/college/CP/FODS/test_assets/campaign_outputs/post_fix/paper_6/pdf_page-2.png): Sections `2.1`, `2.2`, `2.3`, `3.1` render as distinct bold subheadings with regular-weight prose and zero `###` leakage.
