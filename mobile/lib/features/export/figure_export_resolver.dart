import 'package:flutter/foundation.dart';

import '../../data/local_project_repository.dart';
import '../../data/project_figure.dart';
import '../generation/generation_models.dart';

/// Resolves figure identifiers (e.g. `(FIG-A82F1)`, `(fig_1)`) and structured anchor nodes
/// in manuscript section markdown to embedded base64 data URIs with placement metadata
/// before exporting to PDF or DOCX.
Future<PaperDraftPayload> resolveFiguresForExport({
  required PaperDraftPayload paper,
  required LocalProjectRepository repository,
  required String projectId,
}) async {
  try {
    final figures = await repository.listProjectFigures(projectId);
    final draftFigures = paper.figures ?? const <StructuredFigurePayload>[];
    if (figures.isEmpty && draftFigures.isEmpty) {
      return paper;
    }

    final updatedSections = await Future.wait(
      paper.sections.map((section) async {
        var content = section.content;
        for (final fig in figures) {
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
        // Fallback: resolve any markers referencing paper.figures payloads directly
        for (final dFig in draftFigures) {
          final dataUri = dFig.dataUri;
          if (dataUri == null || dataUri.isEmpty) continue;
          final resolvedUri = dataUri.contains('#placement=')
              ? dataUri
              : '$dataUri#placement=${dFig.columnSpan}';
          for (final marker in <String>{
            dFig.id,
            if (dFig.figureId != null) dFig.figureId!,
            'fig_${dFig.figureOrder}',
          }) {
            if (marker.isNotEmpty && content.contains('($marker)')) {
              content = content.replaceAll('($marker)', '($resolvedUri)');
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
