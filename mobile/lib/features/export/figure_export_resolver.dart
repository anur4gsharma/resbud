import 'package:flutter/foundation.dart';

import '../../data/local_project_repository.dart';
import '../../data/project_figure.dart';
import '../generation/generation_models.dart';
import 'docx_export_client.dart';

/// Resolves figure identifiers (e.g. `(FIG-A82F1)`, `(fig_1)`) and structured anchor nodes
/// in manuscript section markdown to embedded base64 data URIs with placement metadata
/// before exporting to PDF or DOCX.
///
/// Historical snapshot figures (`paper.figures`) are resolved **first** (from embedded `dataUri`
/// or persistent `storageKey` in `project_image_blobs`) so exporting an older version never
/// accidentally picks up figures replaced in a later revision.
Future<PaperDraftPayload> resolveFiguresForExport({
  required PaperDraftPayload paper,
  required LocalProjectRepository repository,
  required String projectId,
}) async {
  try {
    final draftFigures = paper.figures ?? const <StructuredFigurePayload>[];
    final projectFigures = await repository.listProjectFigures(projectId);
    if (projectFigures.isEmpty && draftFigures.isEmpty) {
      return paper;
    }

    final updatedSections = await Future.wait(
      paper.sections.map((section) async {
        var content = section.content;

        // 1. Prioritize immutable snapshot figures from paper.figures
        for (final dFig in draftFigures) {
          var dataUri = dFig.dataUri;
          if ((dataUri == null || dataUri.isEmpty) &&
              dFig.storageKey != null &&
              dFig.storageKey!.isNotEmpty) {
            final bytes = await repository.getFigureBytes(dFig.storageKey!);
            if (bytes != null && bytes.isNotEmpty) {
              dataUri = ProjectFigure.formatDataUri(dFig.mimeType, bytes);
            }
          }
          if (dataUri == null || dataUri.isEmpty) continue;
          final resolvedUri = dataUri.contains('#placement=')
              ? dataUri
              : '$dataUri#placement=${dFig.columnSpan}';
          final markers = <String>{
            dFig.id,
            if (dFig.figureId != null) dFig.figureId!,
            'fig_${dFig.figureOrder}',
            'figure_${dFig.figureOrder}',
            'figure${dFig.figureOrder}',
          };
          for (final marker in markers) {
            if (marker.isEmpty) continue;
            final anchorPattern = RegExp(
              '<!--\\s*FIG_ANCHOR:\\s*${RegExp.escape(marker)}\\s*-->|\\[\\[FIG_ANCHOR:${RegExp.escape(marker)}\\]\\]',
            );
            if (content.contains('($marker)')) {
              content = content.replaceAll('($marker)', '($resolvedUri)');
            }
            if (anchorPattern.hasMatch(content)) {
              content = content.replaceAll(
                anchorPattern,
                '\n\n![${dFig.caption}]($resolvedUri)\n\n',
              );
            }
          }
        }

        // 2. Fall back to live project figures for any remaining unresolved markers
        for (final fig in projectFigures) {
          final candidateMarkers = <String>{
            fig.id,
            fig.figureId,
            'fig_${fig.figureNumber}',
            'figure_${fig.figureNumber}',
            'figure${fig.figureNumber}',
          };
          for (final marker in candidateMarkers) {
            if (marker.isEmpty) continue;
            final anchorPattern = RegExp(
              '<!--\\s*FIG_ANCHOR:\\s*${RegExp.escape(marker)}\\s*-->|\\[\\[FIG_ANCHOR:${RegExp.escape(marker)}\\]\\]',
            );
            if (content.contains('($marker)') || anchorPattern.hasMatch(content)) {
              final bytes = fig.cachedBytes ?? await repository.getFigureBytes(fig.storageKey);
              if (bytes != null && bytes.isNotEmpty) {
                final dataUri =
                    '${ProjectFigure.formatDataUri(fig.mimeType, bytes)}#placement=${fig.placement.value}';
                content = content.replaceAll('($marker)', '($dataUri)');
                content = content.replaceAll(
                  anchorPattern,
                  '\n\n![${fig.caption}]($dataUri)\n\n',
                );
              }
            }
          }
        }
        return section.copyWith(content: content);
      }),
    );

    return paper.copyWith(sections: updatedSections);
  } catch (e) {
    debugPrint('Error resolving figures for export: $e');
    return paper;
  }
}

/// Loads an exact immutable [PaperVersion] by [versionId] and resolves its figures
/// for DOCX or PDF export without touching the latest working draft.
Future<({PaperVersion version, PaperDraftPayload resolvedDraft})> prepareVersionForExport({
  required LocalProjectRepository repository,
  required String versionId,
}) async {
  final version = await repository.getPaperVersion(versionId);
  if (version == null) {
    throw StateError('Manuscript version not found: $versionId');
  }
  final draft = PaperDraftPayload.fromJson(version.paper);
  final resolved = await resolveFiguresForExport(
    paper: draft,
    repository: repository,
    projectId: version.projectId,
  );
  return (version: version, resolvedDraft: resolved);
}

/// Exports a specific historical or current manuscript [versionId] as DOCX.
Future<DocxExportResult> exportPaperVersionDocx({
  required LocalProjectRepository repository,
  required PaperExportApi exportApi,
  required String versionId,
}) async {
  final prepared = await prepareVersionForExport(
    repository: repository,
    versionId: versionId,
  );
  return exportApi.exportDocx(
    prepared.resolvedDraft,
    layout: prepared.resolvedDraft.pageLayout,
    includeReviewNotesAppendix: prepared.resolvedDraft.includeReviewNotesAppendix,
  );
}

/// Exports a specific historical or current manuscript [versionId] as PDF.
Future<PdfExportResult> exportPaperVersionPdf({
  required LocalProjectRepository repository,
  required PaperExportApi exportApi,
  required String versionId,
}) async {
  final prepared = await prepareVersionForExport(
    repository: repository,
    versionId: versionId,
  );
  return exportApi.exportPdf(
    prepared.resolvedDraft,
    layout: prepared.resolvedDraft.pageLayout,
    includeReviewNotesAppendix: prepared.resolvedDraft.includeReviewNotesAppendix,
  );
}
