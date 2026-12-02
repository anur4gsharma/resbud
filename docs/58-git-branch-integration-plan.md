# Git Branch Integration Plan (`docs/58-git-branch-integration-plan.md`)

## 1. Repository Inventory Summary

- **Repository Root**: `/home/anur4gsharma/college/CP/FODS`
- **Remote (`origin`)**: `https://github.com/anur4gsharma/resbud`
- **`origin/main` Commit**: `69e2326` (`docs(release): add generation/persistence fix log, acceptance report, and APK checksum`)
- **Local `main` Commit (prior to integration)**: `bababc2` (`origin/main: ahead 2`; matches `origin/feat/ieeetran-and-scientific-figure-system`)
- **Working Tree**: Clean

## 2. Branch Classification Table

| Branch | Unique commits | Required? | Already integrated? | Dependencies | Decision |
|---|---|---|---|---|---|
| `feat/ieee-conference-format` (`f5342c1`) | 0 (ancestor of `origin/main`) | No | Yes (merged via PR #4) | None | **B. Already integrated** — leave untouched |
| `fix/native-word-equations` (`64670b9`) | 0 (ancestor of `origin/main`) | No | Yes (merged via PR #1, #3) | None | **B. Already integrated** — leave untouched |
| `feat/semantic-figure-placement` (`6acc7c6`) | 0 (ancestor of `origin/main`) | No | Yes (merged via PR #4, #5) | `feat/ieee-conference-format` | **B. Already integrated** — leave untouched |
| `origin/fix/generation-response-contract` (`061fbbb`) | 0 (ancestor of `origin/main`) | No | Yes (merged via PR #6) | None | **B. Already integrated** — leave untouched |
| `feat/mobile-product-redesign` (`1bf0452`) | 0 (ancestor of `origin/main`) | No | Yes (merged via PR #7) | None | **B. Already integrated** — leave untouched |
| `fix/final-product-reliability` (`79df92d`) | 1 (`79df92d`) | Yes | No | `origin/main` (`69e2326`) | **A. Required** — integrate first |
| `origin/feat/ieeetran-and-scientific-figure-system` (`bababc2`) | 1 additional (`bababc2`, builds on `79df92d`) | Yes | No | `fix/final-product-reliability` (`79df92d`) | **A. Required** — integrate second |

## 3. Dependency and Overlap Analysis

1. **IEEE Formatting (`feat/ieee-conference-format` vs `feat/ieeetran-and-scientific-figure-system`)**
   - `feat/ieee-conference-format` (`f5342c1`) is already an ancestor of `origin/main` (`69e2326`).
   - `origin/feat/ieeetran-and-scientific-figure-system` (`bababc2`) builds cleanly on top of `origin/main` + `fix/final-product-reliability`, adding the `ieeetran_research_article` template, `ieeetran_pdf.py`, `docx_footnotes.py`, and corresponding Flutter/schema updates without conflicting with the existing IEEE Conference template.

2. **Figure Architecture (`feat/semantic-figure-placement` vs `feat/ieeetran-and-scientific-figure-system`)**
   - `feat/semantic-figure-placement` (`6acc7c6`) is already an ancestor of `origin/main` (`69e2326`).
   - `bababc2` extends `figure_analyzer.py`, `figure_distributor.py`, `figure_planner.py`, `chart_generator.py`, `image_processor.py`, and Flutter `project_figure.dart` / `figure_export_resolver.dart` on top of `origin/main`.

3. **Mobile Application (`feat/mobile-product-redesign`)**
   - `1bf0452` is already an ancestor of `origin/main` (`69e2326`) via PR #7 (`5c63a05`).

4. **Reliability Fixes (`fix/final-product-reliability`)**
   - `79df92d` (`feat(validation): add manuscript sanitizer, provenance checks, and centralized validation gate`) is NOT in `origin/main`.
   - It adds `manuscript_sanitizer.py`, `manuscript_validator.py`, `provenance.py`, and `test_manuscript_validation_gate.py` (27 files changed) and is a direct ancestor of `bababc2`.

5. **Native Mathematical Equations (`fix/native-word-equations`)**
   - `64670b9` is already an ancestor of `origin/main` (`69e2326`) via PR #1 and PR #3.

## 4. Minimal Dependency-Ordered Merge Plan

1. Create `release/resbud-final-integration` from `origin/main` (`69e2326`).
2. Merge `fix/final-product-reliability` (`79df92d`) into `release/resbud-final-integration` (fast-forward / clean merge).
3. Merge `origin/feat/ieeetran-and-scientific-figure-system` (`bababc2`) into `release/resbud-final-integration` (fast-forward / clean merge).
4. Commit integration documentation (`docs/58-git-branch-integration-plan.md`), run full backend and Flutter test suites, and verify all 15 product capabilities.
5. Push `release/resbud-final-integration`, open a GitHub PR targeting `main`, and merge via normal GitHub merge.
6. Build and verify the signed Android release APK (`releases/android/Resbud-release.apk`) from the merged `main` commit.
7. Leave all existing feature/fix branches intact.
