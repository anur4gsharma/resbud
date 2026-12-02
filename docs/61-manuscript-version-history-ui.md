# Manuscript Version History UI & Generated Paper Workspace (`docs/61-manuscript-version-history-ui.md`)

## 1. Top-Bar Version Navigation

- **`PaperEditorPage` AppBar**: Includes a compact `Versions` icon button (`ValueKey('button-manuscript-versions')`, `Icons.layers_outlined`, `tooltip: 'Versions'`) that stays visible on all mobile widths and navigates in one tap to `ManuscriptVersionsPage`.
- **`ProjectInputPage` AppBar**: Displays a compact `Versions` icon button (`ValueKey('button-project-versions')`, `Icons.history`, `tooltip: 'Versions'`) whenever at least one generated version exists for the project.
- **`My Papers` Version History Sheet**: Provides an `All Versions` action that opens `ManuscriptVersionsPage` backed by the exact same `LocalProjectRepository` records.

## 2. Generated Paper Summary Card (`ProjectInputPage`)

When one or more persisted versions exist, the Generated Paper section renders `generated-paper-summary-card` showing:
- Actual manuscript title
- Current version badge (`Version N`)
- Save status badge (`Saved`)
- Paper format (`SavedManuscript.formatTemplateLabel(...)`), citation style (`SavedManuscript.formatCitationStyleLabel(...)`), and last generation timestamp
- Dynamic counts: sections, figures, and authors (shown when > 0, never hardcoded) + generation type (`Initial generation`, `Full regeneration`, etc.)
- Responsive `Wrap` actions: **View Paper**, **Edit Paper**, **Download DOCX**, **Download PDF**, and **View Versions (N)**

When no paper exists, the empty state with the **Generate Paper** CTA is preserved.

## 3. `ManuscriptVersionsPage`

- **Header**: Title `Manuscript Versions` with subtitle `"Every successful generation is preserved here."`
- **Current Version Banner**: Displays `Current Version: V<n>`, `Last generated: <timestamp>`, and a **Compare** button when 2+ versions exist.
- **Chronological Version Cards**: Each card displays version number, `Current` badge (if active), `Saved` status, title, generation type, generation timestamp, paper format, citation style, section/figure/author counts, optional description/restore lineage, and responsive actions:
  - **View** (opens exact historical snapshot in `PaperEditorPage` document/PDF reader)
  - **Download DOCX** / **Download PDF** (exports the selected `versionId` via `exportPaperVersionDocx` / `exportPaperVersionPdf`)
  - Overflow menu (`PopupMenuButton`): **Continue editing**, **Restore as current** (creates a new version without deleting subsequent versions), and **Delete version** (with explicit confirmation explaining dependent asset preservation).
- **Lightweight Version Comparison**: `_VersionComparisonSheet` lets users pick two versions and inspect changed/added/removed sections, figure count changes, reference count changes, and author metadata changes.
- **States**: Handles loading, empty (`No versions available yet`), error with retry, and export failure snackbars cleanly without dummy data.
