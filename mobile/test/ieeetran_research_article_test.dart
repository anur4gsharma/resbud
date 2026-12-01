import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:resbud_mobile/data/local_project_repository.dart';
import 'package:resbud_mobile/features/docx_viewer/docx_document_canvas.dart';
import 'package:resbud_mobile/features/generation/generation_models.dart';

void main() {
  PaperDraftPayload buildTestDraft({bool enablePreprint = false}) {
    return PaperDraftPayload(
      schemaVersion: 1,
      title: 'AI Writes Faster Than Humans Can Review: A Longitudinal Study of an Enterprise Mandate',
      abstractText: 'Enterprises increasingly mandate AI coding tools across engineering teams.',
      keywords: const ['AI coding', 'productivity'],
      pageLayout: 'two_column_academic',
      documentTemplate: 'ieeetran_research_article',
      authors: const [
        AuthorMetadataPayload(
          id: 'a1',
          name: 'Alice Chen',
          order: 1,
          affiliationIds: ['aff1'],
          authorFootnote: 'Alice Chen is now at Example Labs.',
        ),
        AuthorMetadataPayload(id: 'a2', name: 'Bob Patel', order: 2, affiliationIds: ['aff1']),
        AuthorMetadataPayload(id: 'a3', name: 'Carol Diaz', order: 3, affiliationIds: ['aff2']),
        AuthorMetadataPayload(id: 'a4', name: 'David Kim', order: 4, affiliationIds: ['aff3']),
        AuthorMetadataPayload(id: 'a5', name: 'Elena Novak', order: 5, affiliationIds: ['aff2']),
        AuthorMetadataPayload(id: 'a6', name: 'Frank Okafor', order: 6, affiliationIds: ['aff1']),
      ],
      affiliations: const [
        AuthorAffiliationPayload(id: 'aff1', institution: 'Carnegie Mellon University'),
        AuthorAffiliationPayload(id: 'aff2', institution: 'Stanford University'),
        AuthorAffiliationPayload(id: 'aff3', institution: 'Independent Researcher'),
      ],
      sections: const [
        PaperSectionPayload(
          id: 'introduction',
          heading: 'Introduction',
          state: 'draft',
          content:
              'Enterprises are adopting AI coding tools [1].\n\n'
              '## Empirical Setting\n\n'
              '| Outcome | AI Adopted |\n| --- | --- |\n| log(PRs) | +0.354*** |',
        ),
        PaperSectionPayload(
          id: 'appendix_a',
          heading: 'Appendix A: Dataset Summary',
          state: 'draft',
          content: 'Summary of the panel dataset across 364 repositories.',
        ),
      ],
      references: const [
        ReferencePayload(id: 'ref1', text: 'H. He and B. Vasilescu, IEEE TSE, 2026.'),
      ],
      reviewWarnings: const [],
      publicationStatements: const PublicationStatementsPayload(
        dataAvailability: 'Code is archived in a public repository.',
        supplementaryMaterial: 'Appendices A and B provide robustness checks.',
      ),
      preprintOverlay: enablePreprint
          ? const PreprintOverlayPayload(
              enabled: true,
              arxivId: '2607.01904',
              version: 'v3',
              subjectClassification: 'cs.SE',
              submissionDate: '10 Nov 2026',
            )
          : null,
    );
  }

  test('formatTemplateLabel preserves existing templates and resolves IEEEtran label', () {
    expect(
      SavedManuscript.formatTemplateLabel('ieeetran_research_article'),
      'IEEEtran Two-Column Research Paper',
    );
    expect(SavedManuscript.formatTemplateLabel('ieee_conference'), 'IEEE Conference');
    expect(SavedManuscript.formatTemplateLabel('default'), 'Academic Standard');
  });

  test('PaperDraftPayload serializes and deserializes IEEEtran metadata cleanly', () {
    final original = buildTestDraft(enablePreprint: true);
    final jsonMap = original.toJson();
    final roundTripped = PaperDraftPayload.fromJson(jsonMap);

    expect(roundTripped.documentTemplate, 'ieeetran_research_article');
    expect(roundTripped.authors?.first.authorFootnote, 'Alice Chen is now at Example Labs.');
    expect(roundTripped.preprintOverlay?.enabled, true);
    expect(roundTripped.preprintOverlay?.arxivId, '2607.01904');
    expect(roundTripped.publicationStatements?.dataAvailability, 'Code is archived in a public repository.');
  });

  testWidgets('DocxDocumentCanvas renders IEEEtran layout, authors, Column-1 Abstract, and optional arXiv stamp', (tester) async {
    final draftNoStamp = buildTestDraft(enablePreprint: false);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: DocxDocumentCanvas(paper: draftNoStamp, zoom: 1.0),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.textContaining('AI Writes Faster Than Humans Can Review'), findsOneWidget);
    expect(find.textContaining('Carnegie Mellon University'), findsOneWidget);
    expect(find.textContaining('Abstract—Enterprises increasingly mandate'), findsOneWidget);
    expect(find.textContaining('Alice Chen is now at Example Labs.'), findsOneWidget);
    expect(find.textContaining('Data Availability.'), findsOneWidget);
    expect(find.textContaining('arXiv:2607.01904v3'), findsNothing);

    final draftWithStamp = buildTestDraft(enablePreprint: true);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: DocxDocumentCanvas(paper: draftWithStamp, zoom: 1.0),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('arXiv:2607.01904v3  [cs.SE]  10 Nov 2026'), findsOneWidget);
  });
}
