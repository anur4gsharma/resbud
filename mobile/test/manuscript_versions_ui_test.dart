import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:resbud_mobile/data/local_project_repository.dart';
import 'package:resbud_mobile/features/export/docx_export_client.dart';
import 'package:resbud_mobile/features/export/docx_file_saver.dart';
import 'package:resbud_mobile/features/generation/generation_models.dart';
import 'package:resbud_mobile/features/paper_editor/manuscript_versions_page.dart';
import 'package:resbud_mobile/features/project_input/project_input_page.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

import 'helpers/fake_generation_api.dart';

class _RecordingFileSaver implements DocxFileSaver {
  final List<String> savedFiles = [];

  @override
  Future<String> saveDocx({
    required Uint8List bytes,
    required String suggestedFilename,
  }) async {
    savedFiles.add(suggestedFilename);
    return '/tmp/$suggestedFilename';
  }

  @override
  Future<String> savePdf({
    required Uint8List bytes,
    required String suggestedFilename,
  }) async {
    savedFiles.add(suggestedFilename);
    return '/tmp/$suggestedFilename';
  }
}

class _CapturingExportApi implements PaperExportApi {
  PaperDraftPayload? lastExportedDocx;
  PaperDraftPayload? lastExportedPdf;

  @override
  Future<DocxExportResult> exportDocx(
    PaperDraftPayload paper, {
    String? layout,
    bool? includeReviewNotesAppendix,
  }) async {
    lastExportedDocx = paper;
    return DocxExportResult(
      bytes: Uint8List.fromList([0x50, 0x4b, 0x03, 0x04]),
      suggestedFilename: '${paper.title}.docx',
    );
  }

  @override
  Future<PdfExportResult> exportPdf(
    PaperDraftPayload paper, {
    String? layout,
    bool? includeReviewNotesAppendix,
  }) async {
    lastExportedPdf = paper;
    return PdfExportResult(
      bytes: Uint8List.fromList(utf8.encode('%PDF-1.4\n')),
      suggestedFilename: '${paper.title}.pdf',
    );
  }
}

Map<String, Object?> _paperSnapshot(String title, String sectionContent, {String template = 'ieee_conference'}) => {
  'schema_version': 1,
  'title': title,
  'abstract': 'Abstract for $title.',
  'keywords': ['llm', 'agents'],
  'document_template': template,
  'page_layout': 'two_column_academic',
  'authors': [
    {'id': 'a1', 'name': 'Ada Lovelace', 'order': 1},
    {'id': 'a2', 'name': 'Alan Turing', 'order': 2},
  ],
  'sections': [
    {
      'id': 'introduction',
      'heading': 'Introduction',
      'content': sectionContent,
      'state': 'draft',
    },
  ],
  'references': const <Object?>[],
  'review_warnings': const <Object?>[],
};

void main() {
  sqfliteFfiInit();

  void setViewport(WidgetTester tester) {
    tester.view.physicalSize = const Size(900, 1400);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(() {
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });
  }

  Future<void> pumpReal(WidgetTester tester, {int ticks = 15}) async {
    for (var i = 0; i < ticks; i++) {
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 25)));
      await tester.pump(const Duration(milliseconds: 25));
    }
  }

  Future<void> scrollTo(WidgetTester tester, Finder finder) async {
    if (finder.evaluate().isEmpty) {
      await tester.scrollUntilVisible(finder, 250, scrollable: find.byType(Scrollable).first);
    }
    await tester.ensureVisible(finder);
    await tester.pump();
  }

  testWidgets('ManuscriptVersionsPage renders versions, exports exact older version, and compares two versions', (
    tester,
  ) async {
    setViewport(tester);
    late Directory tempDir;
    late LocalProjectRepository repo;
    late LocalProject project;
    await tester.runAsync(() async {
      tempDir = await Directory.systemTemp.createTemp('resbud_mv_ui_');
      repo = await LocalProjectRepository.open(
        path: '${tempDir.path}/mv_ui.sqlite',
        factory: databaseFactoryFfi,
      );
      project = await repo.createProject(
        title: 'Agent Reliability Study',
        projectContext: const {},
        sourceDraft: 'Notes on tool-using agents.',
      );
      await repo.savePaperVersion(
        projectId: project.id,
        schemaVersion: 1,
        paper: _paperSnapshot('Agent Reliability v1', 'Initial introduction prose.'),
        origin: PaperVersionOrigin.generation,
        generationType: PaperGenerationType.initialGeneration,
        paperFormat: 'ieee_conference',
      );
      await repo.savePaperVersion(
        projectId: project.id,
        schemaVersion: 1,
        paper: _paperSnapshot(
          'Agent Reliability v2',
          'Updated introduction prose with expanded benchmarks.',
          template: 'ieeetran_research_article',
        ),
        origin: PaperVersionOrigin.generation,
        generationType: PaperGenerationType.formatRegeneration,
        paperFormat: 'ieeetran_research_article',
      );
    });

    final exportApi = _CapturingExportApi();
    final fileSaver = _RecordingFileSaver();

    await tester.pumpWidget(
      MaterialApp(
        home: ManuscriptVersionsPage(
          project: project,
          repository: repo,
          generationApi: FakeGenerationApi(),
          exportApi: exportApi,
          fileSaver: fileSaver,
        ),
      ),
    );
    await pumpReal(tester);

    expect(find.text('Manuscript Versions'), findsOneWidget);
    expect(find.text('Every successful generation is preserved here.'), findsOneWidget);
    expect(find.text('Current Version: V2'), findsOneWidget);
    expect(find.byKey(const ValueKey('manuscript-version-card-2')), findsOneWidget);
    expect(find.byKey(const ValueKey('manuscript-version-card-1')), findsOneWidget);

    // Export Version 1 (older version) as PDF and verify exact snapshot was exported
    await tester.ensureVisible(find.byKey(const ValueKey('mv-pdf-1')));
    await tester.tap(find.byKey(const ValueKey('mv-pdf-1')));
    await pumpReal(tester);
    expect(exportApi.lastExportedPdf?.title, 'Agent Reliability v1');

    // Open version comparison sheet
    await tester.ensureVisible(find.byKey(const ValueKey('button-compare-versions')));
    await tester.tap(find.byKey(const ValueKey('button-compare-versions')));
    await pumpReal(tester);
    expect(find.text('Compare Versions'), findsOneWidget);
    expect(find.text('Changed sections'), findsOneWidget);
    expect(find.text('introduction'), findsOneWidget);

    await tester.runAsync(() async {
      await repo.close();
      await tempDir.delete(recursive: true);
    });
  });

  testWidgets('ProjectInputPage shows Generated Paper summary card and top-bar Versions action', (
    tester,
  ) async {
    setViewport(tester);
    late Directory tempDir;
    late LocalProjectRepository repo;
    late LocalProject refreshed;
    await tester.runAsync(() async {
      tempDir = await Directory.systemTemp.createTemp('resbud_pi_mv_');
      repo = await LocalProjectRepository.open(
        path: '${tempDir.path}/pi_mv.sqlite',
        factory: databaseFactoryFfi,
      );
      final project = await repo.createProject(
        title: 'Urban Heat Forecasting',
        projectContext: const {'creation_mode': 'document'},
        sourceDraft: 'Notes on urban heat forecasting.',
      );
      await repo.savePaperVersion(
        projectId: project.id,
        schemaVersion: 1,
        paper: _paperSnapshot('Urban Heat Forecasting Paper', 'Body text.'),
        origin: PaperVersionOrigin.generation,
        generationType: PaperGenerationType.initialGeneration,
        paperFormat: 'ieee_conference',
      );
      refreshed = (await repo.getProject(project.id))!;
    });

    await tester.pumpWidget(
      MaterialApp(
        home: ProjectInputPage(
          project: refreshed,
          repository: repo,
          generationApi: FakeGenerationApi(),
          exportApi: _CapturingExportApi(),
          fileSaver: _RecordingFileSaver(),
        ),
      ),
    );
    await pumpReal(tester);

    expect(find.byKey(const ValueKey('button-project-versions')), findsOneWidget);
    await scrollTo(tester, find.byKey(const ValueKey('generated-paper-summary-card')));
    expect(find.byKey(const ValueKey('generated-paper-summary-card')), findsOneWidget);
    expect(find.text('View Versions (1)'), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('button-project-versions')));
    await pumpReal(tester);
    expect(find.byType(ManuscriptVersionsPage), findsOneWidget);
    expect(find.text('Every successful generation is preserved here.'), findsOneWidget);

    await tester.runAsync(() async {
      await repo.close();
      await tempDir.delete(recursive: true);
    });
  });
}
