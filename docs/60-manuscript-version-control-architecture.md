# Manuscript Version Control & Generation History Architecture (`docs/60-manuscript-version-control-architecture.md`)

## 1. Overview

Resbud implements a **local-first, immutable manuscript version-control system** backed by SQLite (`resbud_projects.sqlite`, schema version `6`). Every successful full-paper generation, accepted section regeneration, manual edit, restore, or import creates a new sequential, immutable `PaperVersion` row without overwriting prior versions, while the stateless FastAPI backend continues to perform generation and DOCX/PDF rendering on demand.

## 2. Data Model (`PaperVersion` & SQLite Schema v6)

### `paper_versions` Table

| Column | Type | Purpose |
|---|---|---|
| `id` | `TEXT PRIMARY KEY` | Stable UUIDv4 version identifier |
| `project_id` | `TEXT NOT NULL` | Parent `projects.id` foreign key |
| `manuscript_id` | `TEXT` | Stable manuscript lineage identifier |
| `version_number` | `INTEGER NOT NULL` | Sequential 1-based version number (`UNIQUE(project_id, version_number)`) |
| `version_title` | `TEXT` | Human-readable version title |
| `schema_version` | `INTEGER NOT NULL` | `PaperDraftPayload` schema version |
| `paper_json` | `TEXT NOT NULL` | Complete immutable JSON snapshot (title, abstract, authors, affiliations, sections, figures, equations, tables, citations, references, review_warnings, layout/template) |
| `created_at` | `TEXT NOT NULL` | UTC ISO-8601 timestamp |
| `origin` | `TEXT NOT NULL` | `generation` \| `section_acceptance` \| `manual_edit` \| `import` |
| `generation_status` | `TEXT NOT NULL` | `completed`, `partial`, `restored`, `manual`, `imported` |
| `generation_type` | `TEXT NOT NULL` | `initial_generation`, `full_regeneration`, `source_updated_generation`, `format_regeneration`, `section_regeneration`, `manual_revision`, `imported` |
| `paper_format` | `TEXT NOT NULL` | Template ID (`default`, `ieee_conference`, `ieeetran_research_article`) |
| `citation_style` | `TEXT NOT NULL` | Citation style (`ieee`, `apa_7`, etc.) |
| `source_revision_id` | `TEXT` | Deterministic digest of `source_draft`, `project_context`, and figure metadata |
| `user_description` | `TEXT` | Optional user note / restore description |
| `metadata_json` | `TEXT` | Provider/model info, word counts, missing sections, restore lineage |

### `projects.current_paper_version_id`
Points to the active `PaperVersion.id` for the project. All writes run inside a single SQLite transaction that atomically computes `MAX(version_number) + 1`, inserts the new `paper_versions` row, and updates `projects.current_paper_version_id`.

## 3. Generation Type Classification

On each successful full-paper generation in `ProjectInputPage._persistGeneratedPaper`:
1. `LocalProjectRepository.computeSourceRevisionId(...)` hashes `source_draft`, `project_context`, and attached figure fingerprints.
2. If no prior version exists → `PaperGenerationType.initialGeneration`.
3. Else if `sourceRevisionId` changed from the previous version → `PaperGenerationType.sourceUpdatedGeneration`.
4. Else if `paperFormat` or `citationStyle` changed → `PaperGenerationType.formatRegeneration`.
5. Else → `PaperGenerationType.fullRegeneration`.

If generation fails, no version is created and all prior versions and research inputs remain untouched. If SQLite persistence fails, the generated paper is retained in memory with a **Save failed** banner and **Retry Save** action while prior persisted versions remain intact.

## 4. Immutable Historical Versions & Binary Figure Retention

- Opening or zooming a document never creates a new version.
- Editing or restoring an older version creates a **new** `PaperVersion` (`versionNumber = MAX + 1`) rather than mutating the historical row.
- `LocalProjectRepository.deleteProjectFigure(...)` checks `paper_versions` before deleting image bytes from `ProjectImageStorage` (`project_image_blobs` / disk), ensuring historical versions never point to deleted figure assets.

## 5. Exporting Specific Versions (`exportPaperVersionDocx` / `exportPaperVersionPdf`)

- `prepareVersionForExport(repository, versionId)` loads the exact `PaperVersion` by `versionId` and calls `resolveFiguresForExport(...)`.
- `resolveFiguresForExport(...)` resolves the version snapshot's own `paper.figures` (`dataUri` or `storageKey`) **before** falling back to live `project_figures`, guaranteeing that exporting Version 2 after Version 5 replaces figures/authors/format still exports Version 2's exact snapshot.
- My Papers → Version History exposes **Preview**, **Export DOCX**, **Export PDF**, and **Restore** per version.

## 6. Safe Schema Migration (v5 → v6)

- `_upgradeSchema` adds the 8 new `paper_versions` columns idempotently via `PRAGMA table_info('paper_versions')`.
- Backfills `manuscript_id = project_id` and `generation_type` from `origin` + `version_number` without deleting or altering any `paper_json`.
- Repairs any orphaned `projects.current_paper_version_id` pointers by falling back to the highest surviving `version_number` for that project.
