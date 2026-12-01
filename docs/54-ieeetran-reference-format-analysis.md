# Forensic Reference Format Audit: `2607.01904v3.pdf`

**Reference Document:** `/home/anur4gsharma/Downloads/2607.01904v3.pdf`  
**Title:** *AI Writes Faster Than Humans Can Review: A Longitudinal Study of an Enterprise "2x" Mandate*  
**Authors:** Hao He, Shyam Agarwal, Yegor Denisov-Blanch, Pavel Azaletskiy, Sanmi Koyejo, and Bogdan Vasilescu  
**Pages:** 19 (Main text + References: pp. 1–13; Supplementary Materials / Appendices: pp. 14–19)  
**PDF Generator Metadata:** `Creator: arXiv GenPDF (tex2pdf:07e334b)`, `Producer: pikepdf 8.15.1`

---

## 1. Document Class Identification (Evidence-Based)

Direct inspection of `pdfinfo`, `pdffonts`, and the exact PostScript point (`bp`, `1 in = 72 bp`) coordinates extracted via `pypdf` content-stream analysis provides definitive evidence that the reference PDF was compiled with LaTeX using an **`IEEEtran`-style two-column 10 pt layout** (`\documentclass[conference]{IEEEtran}` or `\documentclass[10pt,conference]{IEEEtran}` geometry with `booktabs` tables and `caption` formatting producing `TABLE <ROMAN>:` / `Fig. <N>:`, plus an optional arXiv preprint stamp overlay):

1. **TeX-to-PDF scaling signature:** Every measured font size matches standard TeX `pt` scaled by `72 / 72.27 = 0.996264` (`10 pt` TeX = `9.96 bp`, `12 pt` TeX leading = `11.96 bp`, `9 pt` TeX = `8.97 bp`, `8 pt` TeX = `7.97 bp`, `24 pt` TeX = `23.91 bp`, `11 pt` TeX = `10.96 bp`).
2. **Column geometry signature:** Two equal columns of width `251.06 bp` (`252 pt` TeX = `3.5 in` = `5040 twips`) separated by a `11.96 bp` (`12 pt` TeX = `1/6 in` = `240 twips`) gutter, totaling `514.08 bp` (`516 pt` TeX) on US Letter (`612 x 792 bp`), with symmetric `48.96 bp` (`0.68 in`) left/right margins.
3. **IEEEtran structural markers:**
   - Full-width title + centered inline author list with symbolic superscripts (`*`, `†`, `‡`) + grouped centered affiliation line.
   - Abstract placed in **Column 1** (left column) in **bold/medium 9 pt serif** with bold-italic `Abstract—` run-in label, immediately followed by `I. INTRODUCTION` in the same left column—**not** a full-width abstract and **no** mandatory `Index Terms—` block.
   - No horizontal separator rule above footnotes (`\footnoterule` suppressed, matching `IEEEtran.cls`).
   - Roman-numeral centered small-caps level-1 headings in regular weight (`I. INTRODUCTION`), alphabetical italic level-2 headings (`A. ...`), and `2em`-indented italic run-in level-3 headings (`a) ...:`).
   - `booktabs` statistical tables (`0.8 pt` top/bottom rules, `0.5 pt` midrules, zero vertical borders).

---

## 2. Page Geometry & Column Dimensions

Measured directly from `pypdf` MediaBox and text/graphics coordinates across Pages 1–19:

| Metric | Measured PDF (`bp`) | TeX Equivalent (`pt`) | Inches / Twips |
| --- | --- | --- | --- |
| **Page Size** | `612.00 x 792.00 bp` (US Letter) | `614.30 x 794.97 pt` | `8.50 x 11.00 in` |
| **Left Margin** | `48.96 bp` | `49.14 pt` | `0.680 in` (`979 twips`) |
| **Right Margin** | `48.96 bp` (`612 - 563.04`) | `49.14 pt` | `0.680 in` (`979 twips`) |
| **Top Margin (to cap height)** | `~52.0 bp` (top baseline `y=733.09 bp` on body pages; title baseline `y=720.77 bp` on p. 1) | `~52.2 pt` | `~0.722 in` (`1040 twips`) |
| **Bottom Margin (body floor)** | `~75.55 bp` (last body/footnote baseline `y=75.55 bp`) | `~75.8 pt` | `~0.75 in` (`1080 twips` above footer, footer baseline at `y=35.12 bp`) |
| **Text Width (total)** | `514.08 bp` (`48.96` to `563.04`) | `516.0 pt` | `7.140 in` |
| **Column 1 Bounds** | `x = 48.96` to `300.02 bp` (`width = 251.06 bp`) | `252.0 pt` | `3.487 in` |
| **Column 2 Bounds** | `x = 311.98` to `563.04 bp` (`width = 251.06 bp`) | `252.0 pt` | `3.487 in` |
| **Column Gutter** | `11.96 bp` (`311.98 - 300.02`) | `12.0 pt` | `0.166 in` (`239–240 twips`) |
| **Page Number Baseline** | `y = 35.12 bp` (centered around `x = 306 bp`) | — | `0.488 in` from bottom |

---

## 3. Font Inventory & Typographic Hierarchy

`pdffonts` reports the following embedded Type 1 / OpenType font families:

- **Prose Serif:** `NimbusRomNo9L-Regu` (Regular), `NimbusRomNo9L-Medi` (Bold/Medium), `NimbusRomNo9L-ReguItal` (Italic), `NimbusRomNo9L-MediItal` (Bold-Italic).
- **Mathematics:** `CMR10`, `CMR9`, `CMR7`, `CMR6` (Computer Modern Roman); `CMMI10`, `CMMI9`, `CMMI7`, `CMMI6` (Computer Modern Math Italic); `CMSY10`, `CMSY9`, `CMSY8`, `CMSY7`, `CMSY6` (Computer Modern Symbols, including `*`, `†`, `‡`, `×`, `−`, `∼`); `MSBM10` (AMS Blackboard Bold).
- **Monospace Inline Code:** `NimbusMonL-Regu`.
- **Preprint Margin Stamp (p. 1):** `NimbusRoman-Regular` (`20 bp`, `#808080`, rotated 90° CCW).
- **Embedded Vector Figures:** `OpenSans` / `OpenSans-Bold`.

### Measured Element Typography

| Element | Font Style | Size (`bp` / TeX `pt`) | Leading (`bp` / TeX `pt`) | Alignment & Indentation |
| --- | --- | --- | --- | --- |
| **Paper Title (p. 1)** | Regular serif (`NimbusRomNo9L-Regu`, NOT bold) | `23.91` (`24 pt`) | `27.90` (`28 pt`) | Centered across full text width; natural wrapping (2 lines in reference) |
| **Authors Line (p. 1)** | Regular serif + `CMSY8` superscripts (`7.97 bp` / `8 pt`) | `10.96` (`11 pt`) | `12.48` to affil line | Centered inline list: `A,* B,* C,† D,‡ and E†`; `661.49 bp` (`31.38 bp` below title line 2) |
| **Affiliations Line (p. 1)** | Regular serif + `CMSY8` prefix markers | `9.96` (`10 pt`) | `~12.0` | Centered grouped row: `*Inst A   †Inst B   ‡Inst C`; `649.01 bp` (`35.47 bp` above abstract) |
| **Abstract** | `Abstract` in Bold-Italic (`MediItal`) + `—` + body in Bold/Medium (`Medi`) | `8.97` (`9 pt`) | `9.96` (`10 pt`) | **Column 1 only**; justified; first-line indent `9.97 bp` (`10 pt`) |
| **Primary Heading (H1)** | Regular serif **Small Caps** (`9.96 bp` caps / `7.97 bp` small caps; NOT bold) | `9.96 / 7.97` (`10 / 8 pt`) | `12.0` | Centered within column; `I. INTRODUCTION`; ~`22.3 bp` baseline gap before, ~`17.7 bp` after |
| **Secondary Heading (H2)** | Regular Italic (`NimbusRomNo9L-ReguItal`, NOT bold) | `9.96` (`10 pt`) | `12.0` | Left-aligned within column; `A. Title`; ~`22.4 bp` gap before, ~`16.6–18.7 bp` after |
| **Third-Level Heading (H3)** | Regular Italic run-in (`NimbusRomNo9L-ReguItal`) | `9.96` (`10 pt`) | `11.96` (`12 pt`) | Indented `19.92 bp` (`20 pt` / `2 em`); lowercase letter `a) Heading:` followed immediately by regular prose |
| **Body Paragraphs** | Regular serif (`NimbusRomNo9L-Regu`) | `9.96` (`10 pt`) | `11.96` (`12 pt`) | Fully justified; first-line indent `9.97 bp` (`10 pt` / `1 em`); `0 pt` extra inter-paragraph gap (compact flow; ~`0.4–1.0 pt` when TeX `\parskip` flexes) |
| **Footnotes** | Regular serif (`NimbusRomNo9L-Regu`) + `5.98 bp` (`6 pt`) superscript marker | `7.97` (`8 pt`) | `8.97` (`9 pt`) | Bottom of column; first-line indent `~8 bp`; **no horizontal separator rule** above footnotes |
| **Display Equations** | Computer Modern math (`CMMI10`, `CMR10`, `CMSY10`, `CMMI7`, `CMR7`) | `9.96` (`10 pt`) / `6.97` (`7 pt`) scripts | — | Centered in column; `(N)` right-aligned flush to column right edge (`x = 300.02` or `563.04 bp`); document-wide sequential `(1)`, `(2)`, ... |
| **Table Captions** | Regular serif (`NimbusRomNo9L-Regu`) | `9.96` (`10 pt`) | `11.96` (`12 pt`) | Above table; `TABLE <ROMAN>: <Sentence-style title>`; centered if 1 line, justified if multi-line |
| **Table Body** | Regular serif + `CMR9`/`CMMI9`/`CMSY9` | `8.97` (`9 pt`) / `5.98 bp` sig stars | `9.96` (`10 pt`) data; `15.17 bp` header→row1 | `booktabs` horizontal rules (`0.80 bp` top/bottom, `0.50 bp` midrule), **no vertical borders**; left-aligned text, right-aligned numbers |
| **Figure Captions** | Regular serif (`NimbusRomNo9L-Regu`) | `9.96` (`10 pt`) | `11.96` (`12 pt`) | Below figure; `Fig. <N>: <Caption text>`; centered if 1 line, justified if multi-line |
| **Publication Statements** | Bold run-in label (`NimbusRomNo9L-Medi`) + Regular body | `9.96` (`10 pt`) | `11.96` (`12 pt`) | First-line indent `9.96 bp` (`1 em`); e.g. **`Data Availability.`** / **`Supplementary Material.`** |
| **References Heading** | Regular serif Small Caps (`R` 10pt + `EFERENCES` 8pt) | `9.96 / 7.97` | `12.0` | Centered within column |
| **Reference Entries** | Regular serif + Italic venue/journal titles | `8.97` (`9 pt`) | `9.96` (`10 pt`) | Two-column flow; hanging indent `19.92 bp` (`~20 pt`); square-bracket `[N]` numbering |
| **Appendices** | Regular serif Small Caps (2 lines: `APPENDIX A` + `DATASET SUMMARY`) | `9.96 / 7.97` | `11.95` (`12 pt`) | Centered within column; `APPENDIX <LETTER>` followed by uppercase small-caps title; internal subheadings use `A.`, `B.` italic |
| **Page Number** | Regular serif (`NimbusRomNo9L-Regu`) | `9.96` (`10 pt`) | — | Centered at `y = 35.12 bp` from bottom; Arabic numeral (`1`, `2`, ..., `19`) |

---

## 4. Representative Page-by-Page Observations

- **Page 1:** Full-width regular-weight 24 pt centered title (wraps naturally across 2 lines), centered 11 pt inline author list with `*`/`†`/`‡` symbols, centered 10 pt grouped affiliation line, optional vertical rotated arXiv stamp in the left margin (`x ≈ 24 bp`), **Column 1** starts with indented bold 9 pt `Abstract—` followed by `I. INTRODUCTION`, and **Column 2** continues `I. INTRODUCTION` from the top (`y = 613.54 bp`, aligned with the top of the Abstract!). Bottom of Column 1 carries the unruled 8 pt author footnote (`Hao He is now at Microsoft; work done while at Carnegie Mellon.`).
- **Page 3:** Top-aligned scientific figure (`Fig. 1:`) in Column 2 with inset panel and caption below; Column 1 transitions from `B. Complementary Investments...` into `III. METHODS` and `A. Case Company...`; Column 2 shows `B. Data Collection and Processing`, `a) Pull-request (PR) and review history:`, `b) AI-tool usage logs:`, and an unruled bottom footnote `^1`.
- **Page 4 & Page 6:** Display equations `(1)`–`(4)` centered with right-aligned equation numbers; multi-line equations `(2)`–`(4)` break cleanly across two lines; consecutive footnote markers `5,6` and unruled bottom footnotes `^2–^6`.
- **Page 7:** Stacked `TABLE I:` and `TABLE II:` in Column 1 with `booktabs` horizontal rules (`0.8 pt` top/bottom, `0.5 pt` midrule), zero vertical borders, right-aligned numeric columns with significance superscripts (`+`, `*`, `**`, `***`), and inline math in captions.
- **Page 8:** Paired charts (`Fig. 5`, `Fig. 6`, `Fig. 7`) + `TABLE III:` with grouped indented rows (`Seniority tier`, `Repository cohort`) and run-in third-level headings `a)`, `b)`, `c)`.
- **Page 10:** `VI. CONCLUSION` followed immediately by indented bold run-in publication statements **`Data Availability.`** and **`Supplementary Material.`**.
- **Page 11–13:** Centered `REFERENCES` heading, dense two-column 9 pt IEEE bibliography with `[1]`–`[68]` hanging indent (`19.92 bp`), italicized journal/conference titles, and online URLs.
- **Page 14 & Page 19:** Supplementary Materials / Appendices (`APPENDIX A / DATASET SUMMARY`, `APPENDIX B / AUTOMATED-ACCOUNT DETECTION`, `APPENDIX C`), `TABLE V` and `TABLE XI`, and full-width two-panel figure (`Fig. 15`) spanning both columns at the top of Page 19.

---

## 5. Key Differences vs. Existing Resbud `ieee_conference` Preset

| Aspect | Existing `ieee_conference` | New `ieeetran_research_article` |
| --- | --- | --- |
| **Page Margins** | `0.75 in` T/B, `0.625 in` L/R (`45 pt`); PDF uses A4 (`54 pt` margin, `20 pt` gutter) | **US Letter (`612 x 792 pt`)**, `49 pt` (`0.68 in`) L/R, `52 pt` (`0.72 in`) top, `75 pt` bottom, `12 pt` (`0.166 in`) gutter |
| **Title Weight** | 24 pt Bold | **24 pt Regular** (non-bold, Title Case, centered) |
| **Author Block** | Multi-column author grid table (with dept/email per cell) | **Centered inline author list** with `*`, `†`, `‡` markers + **grouped centered affiliation line** below; emails optional |
| **Abstract Placement** | Spans page or starts after author grid with `Index Terms—` | **Inside Column 1 (left column)**, `9 pt` bold (`Abstract—` bold-italic), **no mandatory Index Terms**, **Column 2 continues Introduction at same vertical height** |
| **H1 Headings** | Bold Small Caps (`I. INTRODUCTION`) | **Regular-weight Small Caps** (`I. INTRODUCTION`), centered |
| **H3 Headings** | `1) Heading:` separate heading line | **`a) Heading:` italic run-in** (`2 em` indent, prose continues on same line) |
| **Body Paragraphs** | Unindented with `4 pt` space after | **1 em (`10 pt`) first-line indent**, compact spacing, `12 pt` leading (`1.2x` of 10 pt) |
| **Tables** | `Table Grid` (all vertical + horizontal borders) | **`booktabs` style** (`0.8 pt` top/bottom, `0.5 pt` midrule, **no vertical borders**), `TABLE I:` regular 10 pt caption above |
| **Figure Captions** | `Fig. 1. Caption` (`8–8.5 pt` italic) | **`Fig. 1: Caption`** (`10 pt` regular, centered if 1 line / justified if multi-line) |
| **Footnotes** | Not supported as page/column footnotes | **Unruled `8 pt` footnotes** + first-page author notes |
| **Publication Statements** | Not separated | **Indented bold run-in labels** (`Data Availability.`, `Supplementary Material.`, `Funding.`, `Conflict of Interest.`, `Acknowledgments.`) |
| **Appendices** | Not structured separately | **Dedicated `APPENDIX A` / `TITLE` centered small-caps headings** with independent lettering and subheadings |
| **arXiv Preprint Overlay** | None | **Optional (default disabled)** vertical rotated left-margin stamp on Page 1 |
