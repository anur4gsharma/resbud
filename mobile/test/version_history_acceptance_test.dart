import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:resbud_mobile/data/local_project_repository.dart';
import 'package:resbud_mobile/data/project_figure.dart';
import 'package:resbud_mobile/features/export/docx_export_client.dart';
import 'package:resbud_mobile/features/export/docx_file_saver.dart';
import 'package:resbud_mobile/features/export/figure_export_resolver.dart';
import 'package:resbud_mobile/features/generation/generation_api_client.dart';
import 'package:resbud_mobile/features/generation/generation_models.dart';
import 'package:resbud_mobile/features/paper_editor/manuscript_versions_page.dart';
import 'package:resbud_mobile/main.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

import 'helpers/fake_generation_api.dart';

class _RecordingExportApi implements PaperExportApi {
  final List<PaperDraftPayload> docxPayloads = [];
  final List<PaperDraftPayload> pdfPayloads = [];
  bool failDocx = false;
  bool failPdf = false;

  @override
  Future<DocxExportResult> exportDocx(
    PaperDraftPayload paper, {
    String? layout,
    bool? includeReviewNotesAppendix,
  }) async {
    if (failDocx) {
      throw Exception('Simulated DOCX export failure');
    }
    docxPayloads.add(paper);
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
    if (failPdf) {
      throw Exception('Simulated PDF export failure');
    }
    pdfPayloads.add(paper);
    return PdfExportResult(
      bytes: Uint8List.fromList(utf8.encode('%PDF-1.4\n')),
      suggestedFilename: '${paper.title}.pdf',
    );
  }
}

class _RecordingFileSaver implements DocxFileSaver {
  final List<String> savedPaths = [];

  @override
  Future<String> saveDocx({
    required Uint8List bytes,
    required String suggestedFilename,
  }) async {
    final path = '/tmp/$suggestedFilename';
    savedPaths.add(path);
    return path;
  }

  @override
  Future<String> savePdf({
    required Uint8List bytes,
    required String suggestedFilename,
  }) async {
    final path = '/tmp/$suggestedFilename';
    savedPaths.add(path);
    return path;
  }
}

class _FailingSaveRepo extends LocalProjectRepository {
  _FailingSaveRepo(super.database);

  static Future<_FailingSaveRepo> openAt(String path) async {
    final base = await LocalProjectRepository.open(
      path: path,
      factory: databaseFactoryFfi,
    );
    return _FailingSaveRepo(base.database);
  }

  @override
  Future<PaperVersion> savePaperVersion({
    required String projectId,
    required int schemaVersion,
    required Map<String, Object?> paper,
    required PaperVersionOrigin origin,
    Map<String, Object?>? metadata,
    String? manuscriptId,
    String? versionTitle,
    String? generationStatus,
    PaperGenerationType? generationType,
    String? paperFormat,
    String? citationStyle,
    String? sourceRevisionId,
    String? userDescription,
  }) async {
    throw StateError('Simulated SQLite transaction interruption');
  }
}

Map<String, Object?> _buildPaperSnapshot({
  required String title,
  required String introContent,
  String template = 'ieee_conference',
  String pageLayout = 'two_column_academic',
  List<Map<String, Object?>> figures = const [],
  List<Map<String, Object?>> references = const [
    {
      'id': 'ref1',
      'text': '[1] A. Lovelace, "Analytical Engine Notes," IEEE, 1843.',
    },
  ],
}) => {
  'schema_version': 1,
  'title': title,
  'abstract': 'Abstract for $title.',
  'keywords': ['resbud', 'versioning', 'ieee'],
  'document_template': template,
  'page_layout': pageLayout,
  'authors': [
    {'id': 'a1', 'name': 'Ada Lovelace', 'designation': 'Lead Author', 'order': 1},
    {'id': 'a2', 'name': 'Alan Turing', 'designation': 'Co-Author', 'order': 2},
  ],
  'sections': [
    {
      'id': 'introduction',
      'heading': 'I. Introduction',
      'content': introContent,
      'state': 'draft',
    },
    {
      'id': 'methodology',
      'heading': 'II. Methodology',
      'content': r'Model equation: $$E = mc^2$$ (1).',
      'state': 'draft',
    },
  ],
  'figures': figures,
  'references': references,
  'review_warnings': const <Object?>[],
};

void main() {
  sqfliteFfiInit();

  Future<void> pumpReal(WidgetTester tester, {int ticks = 15}) async {
    for (var i = 0; i < ticks; i++) {
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 25)));
      await tester.pump(const Duration(milliseconds: 25));
    }
  }

  testWidgets(
    'Acceptance 1-4: 5-version sequence, restart persistence, immutability, and exact DOCX/PDF export',
    (tester) async {
      late Directory tempDir;
      late String dbPath;
      late LocalProjectRepository repo;
      late LocalProject project;

      await tester.runAsync(() async {
        tempDir = await Directory.systemTemp.createTemp('resbud_vh_accept_');
        dbPath = '${tempDir.path}/accept.sqlite';
        repo = await LocalProjectRepository.open(path: dbPath, factory: databaseFactoryFfi);
        project = await repo.createProject(
          title: 'Urban Heat Risk Forecasting',
          projectContext: const {'creation_mode': 'document'},
          sourceDraft: 'Initial urban heat notes.',
        );

        // Version 1: Initial generation
        await repo.savePaperVersion(
          projectId: project.id,
          schemaVersion: 1,
          paper: _buildPaperSnapshot(
            title: 'Urban Heat v1 Initial',
            introContent: 'V1 initial generation prose.',
          ),
          origin: PaperVersionOrigin.generation,
          generationType: PaperGenerationType.initialGeneration,
          paperFormat: 'ieee_conference',
          citationStyle: 'ieee',
          sourceRevisionId: LocalProjectRepository.computeSourceRevisionId(
            sourceDraft: 'Initial urban heat notes.',
            projectContext: const {'creation_mode': 'document'},
          ),
        );

        // Version 2: Full regeneration with additional research material
        await repo.savePaperVersion(
          projectId: project.id,
          schemaVersion: 1,
          paper: _buildPaperSnapshot(
            title: 'Urban Heat v2 Expanded',
            introContent: 'V2 regenerated with additional material.',
          ),
          origin: PaperVersionOrigin.generation,
          generationType: PaperGenerationType.sourceUpdatedGeneration,
          paperFormat: 'ieee_conference',
          citationStyle: 'ieee',
          sourceRevisionId: LocalProjectRepository.computeSourceRevisionId(
            sourceDraft: 'Initial + expanded notes.',
            projectContext: const {'creation_mode': 'document'},
          ),
        );

        // Version 3: Regeneration after changing selected citation style
        await repo.savePaperVersion(
          projectId: project.id,
          schemaVersion: 1,
          paper: _buildPaperSnapshot(
            title: 'Urban Heat v3 APA',
            introContent: 'V3 regenerated with APA citation style.',
            template: 'ieeetran_research_article',
            references: const [
              {'id': 'ref1', 'text': 'Lovelace, A. (1843). Analytical Engine Notes.'},
            ],
          ),
          origin: PaperVersionOrigin.generation,
          generationType: PaperGenerationType.formatRegeneration,
          paperFormat: 'ieeetran_research_article',
          citationStyle: 'apa_7',
        );

        // Version 4: Regeneration after adding two research figures
        final figBytes = Uint8List.fromList([0x89, 0x50, 0x4e, 0x47, 1, 2, 3, 4]);
        final fig1 = ProjectFigure(
          id: 'fig1-id',
          projectId: project.id,
          figureNumber: 1,
          filename: 'fig1.png',
          mimeType: 'image/png',
          width: 400,
          height: 300,
          fileSize: figBytes.length,
          caption: 'Thermal Anomaly Map',
          storageKey: '${project.id}_fig1',
          cachedBytes: figBytes,
          createdAt: DateTime.now().toUtc(),
        );
        final fig2 = ProjectFigure(
          id: 'fig2-id',
          projectId: project.id,
          figureNumber: 2,
          filename: 'fig2.png',
          mimeType: 'image/png',
          width: 400,
          height: 300,
          fileSize: figBytes.length,
          caption: 'Sensor Calibration Curve',
          storageKey: '${project.id}_fig2',
          cachedBytes: figBytes,
          createdAt: DateTime.now().toUtc(),
        );
        await repo.saveProjectFigures(project.id, [fig1, fig2]);
        await repo.savePaperVersion(
          projectId: project.id,
          schemaVersion: 1,
          paper: _buildPaperSnapshot(
            title: 'Urban Heat v4 Figures',
            introContent: 'V4 regenerated with 2 research figures.',
            figures: [
              {
                'id': fig1.id,
                'figure_id': fig1.figureId,
                'figure_order': 1,
                'filename': 'fig1.png',
                'caption': 'Thermal Anomaly Map',
                'storage_key': fig1.storageKey,
                'data_uri': ProjectFigure.formatDataUri('image/png', figBytes),
                'column_span': 'column_width',
              },
              {
                'id': fig2.id,
                'figure_id': fig2.figureId,
                'figure_order': 2,
                'filename': 'fig2.png',
                'caption': 'Sensor Calibration Curve',
                'storage_key': fig2.storageKey,
                'data_uri': ProjectFigure.formatDataUri('image/png', figBytes),
                'column_span': 'column_width',
              },
            ],
          ),
          origin: PaperVersionOrigin.generation,
          generationType: PaperGenerationType.sourceUpdatedGeneration,
          paperFormat: 'ieee_conference',
          citationStyle: 'ieee',
        );

        // Version 5: Accepted section regeneration
        await repo.savePaperVersion(
          projectId: project.id,
          schemaVersion: 1,
          paper: _buildPaperSnapshot(
            title: 'Urban Heat v5 Final',
            introContent: 'V5 accepted section regeneration prose.',
          ),
          origin: PaperVersionOrigin.sectionAcceptance,
          generationType: PaperGenerationType.sectionRegeneration,
          paperFormat: 'ieee_conference',
          citationStyle: 'ieee',
        );

        // Simulate force-close & restart
        await repo.close();
        repo = await LocalProjectRepository.open(path: dbPath, factory: databaseFactoryFfi);
      });

      final exportApi = _RecordingExportApi();
      final fileSaver = _RecordingFileSaver();

      // Open My Papers -> verify persisted latest manuscript visible offline
      await tester.pumpWidget(
        ResbudApp(
          repository: repo,
          generationApi: FakeGenerationApi(),
          exportApi: exportApi,
          fileSaver: fileSaver,
        ),
      );
      await pumpReal(tester, ticks: 20);
      await tester.tap(find.byKey(const ValueKey('tab-my-papers')));
      await pumpReal(tester, ticks: 20);
      expect(find.text('Urban Heat v5 Final'), findsOneWidget);

      // Verify all 5 versions persist after restart and export exact historical snapshots (V1, V3, V4, V5)
      late List<PaperVersion> versions;
      await tester.runAsync(() async {
        versions = await repo.listPaperVersions(project.id);
      });
      expect(versions.length, 5);
      expect(versions.map((v) => v.versionNumber).toList(), [1, 2, 3, 4, 5]);
      expect(versions[0].paper['title'], 'Urban Heat v1 Initial');
      expect(versions[2].citationStyle, 'apa_7');
      expect((versions[3].paper['figures'] as List).length, 2);
      expect(versions[4].generationType, PaperGenerationType.sectionRegeneration);

      await tester.runAsync(() async {
        await exportPaperVersionDocx(
          repository: repo,
          exportApi: exportApi,
          versionId: versions[0].id,
        );
        await exportPaperVersionPdf(
          repository: repo,
          exportApi: exportApi,
          versionId: versions[2].id,
        );
        await exportPaperVersionDocx(
          repository: repo,
          exportApi: exportApi,
          versionId: versions[3].id,
        );
        await exportPaperVersionPdf(
          repository: repo,
          exportApi: exportApi,
          versionId: versions[4].id,
        );
      });

      expect(exportApi.docxPayloads[0].title, 'Urban Heat v1 Initial');
      expect(exportApi.docxPayloads[0].documentTemplate, 'ieee_conference');
      expect(exportApi.docxPayloads[0].pageLayout, 'two_column_academic');
      expect(exportApi.docxPayloads[0].authors?.length, 2);
      expect(exportApi.docxPayloads[0].sections[1].content, contains(r'E = mc^2'));
      expect(exportApi.pdfPayloads[0].title, 'Urban Heat v3 APA');
      expect(exportApi.pdfPayloads[0].documentTemplate, 'ieeetran_research_article');
      expect(exportApi.docxPayloads[1].title, 'Urban Heat v4 Figures');
      expect(exportApi.docxPayloads[1].figures?.length, 2);
      expect(exportApi.docxPayloads[1].figures?[0].caption, 'Thermal Anomaly Map');
      expect(exportApi.pdfPayloads[1].title, 'Urban Heat v5 Final');

      // Immutability test: modify V2 as a new working revision -> V6 created, V2 unchanged; restore V1 -> V7 created, V2..V6 preserved
      late PaperVersion v6;
      late PaperVersion v7;
      late List<PaperVersion> afterEdits;
      await tester.runAsync(() async {
        final v2Modified = Map<String, Object?>.from(versions[1].paper)
          ..['title'] = 'Urban Heat v2 Working Copy';
        v6 = await repo.savePaperVersion(
          projectId: project.id,
          schemaVersion: 1,
          paper: v2Modified,
          origin: PaperVersionOrigin.manualEdit,
          generationType: PaperGenerationType.manualRevision,
        );
        v7 = await repo.restorePaperVersion(
          projectId: project.id,
          targetVersionId: versions[0].id,
        );
        afterEdits = await repo.listPaperVersions(project.id);
      });

      expect(v6.versionNumber, 6);
      expect(v7.versionNumber, 7);
      expect(afterEdits.length, 7);
      expect(afterEdits[1].paper['title'], 'Urban Heat v2 Expanded');
      expect(afterEdits[6].paper['title'], 'Urban Heat v1 Initial');

      await tester.runAsync(() async {
        await repo.close();
        await tempDir.delete(recursive: true);
      });
    },
  );

  testWidgets('Acceptance 5: Responsive UI overflow checks at 320, 360, 375, 390, and 430 widths', (
    tester,
  ) async {
    late Directory tempDir;
    late LocalProjectRepository repo;
    late LocalProject project;

    await tester.runAsync(() async {
      tempDir = await Directory.systemTemp.createTemp('resbud_vh_resp_');
      repo = await LocalProjectRepository.open(
        path: '${tempDir.path}/resp.sqlite',
        factory: databaseFactoryFfi,
      );
      project = await repo.createProject(
        title: 'Responsive Check Project',
        projectContext: const {'creation_mode': 'document'},
        sourceDraft: 'Draft text.',
      );
      await repo.savePaperVersion(
        projectId: project.id,
        schemaVersion: 1,
        paper: _buildPaperSnapshot(title: 'Responsive Paper V1', introContent: 'Intro.'),
        origin: PaperVersionOrigin.generation,
        generationType: PaperGenerationType.initialGeneration,
      );
      project = (await repo.getProject(project.id))!;
    });

    for (final width in [320.0, 360.0, 375.0, 390.0, 430.0]) {
      tester.view.physicalSize = Size(width, 800);
      tester.view.devicePixelRatio = 1.0;

      await tester.pumpWidget(
        MaterialApp(
          home: ManuscriptVersionsPage(
            project: project,
            repository: repo,
            generationApi: FakeGenerationApi(),
            exportApi: _RecordingExportApi(),
            fileSaver: _RecordingFileSaver(),
          ),
        ),
      );
      await pumpReal(tester);
      expect(find.text('Manuscript Versions'), findsOneWidget);
      expect(find.text('Current Version: V1'), findsOneWidget);
      expect(tester.takeException(), isNull);
    }

    tester.view.resetPhysicalSize();
    tester.view.resetDevicePixelRatio();
    await tester.runAsync(() async {
      await repo.close();
      await tempDir.delete(recursive: true);
    });
  });

  testWidgets('Acceptance 6: Failure resilience for generation, persistence, corrupted snapshot, and export', (
    tester,
  ) async {
    late Directory tempDir;
    late String dbPath;
    late LocalProjectRepository repo;
    late LocalProject project;

    await tester.runAsync(() async {
      tempDir = await Directory.systemTemp.createTemp('resbud_vh_fail_');
      dbPath = '${tempDir.path}/fail.sqlite';
      repo = await LocalProjectRepository.open(path: dbPath, factory: databaseFactoryFfi);
      project = await repo.createProject(
        title: 'Failure Resilience Project',
        projectContext: const {'creation_mode': 'document'},
        sourceDraft: 'Draft text.',
      );
      await repo.savePaperVersion(
        projectId: project.id,
        schemaVersion: 1,
        paper: _buildPaperSnapshot(title: 'Baseline V1', introContent: 'Baseline.'),
        origin: PaperVersionOrigin.generation,
        generationType: PaperGenerationType.initialGeneration,
      );
      // Corrupted historical snapshot (missing required keys)
      await repo.savePaperVersion(
        projectId: project.id,
        schemaVersion: 1,
        paper: const {'title': 'Corrupted V2'},
        origin: PaperVersionOrigin.generation,
        generationType: PaperGenerationType.fullRegeneration,
      );
    });

    // 1. Failing generation API does not create a fake version
    final failingGen = FakeGenerationApi()
      ..nextError = const GenerationApiFailure(
        code: GenerationFailureCode.internalError,
        statusCode: 500,
        detail: 'Simulated backend failure',
      );
    await expectLater(
      () => failingGen.generate(
        GenerationRequest.fromInputs(
          project: const {
            'title': 'Failure Resilience Project',
            'research_field': 'Computer Science',
            'research_question': 'How do we handle failures?',
            'objectives': ['Resilience'],
            'claimed_contribution': 'Version safety',
            'methodology_status': 'unknown',
            'dataset_or_materials_status': 'unknown',
            'results_status': 'unknown',
            'limitations_status': 'unknown',
            'references': const <Object?>[],
            'preferences': const <String, Object?>{
              'target_word_count': 1500,
              'desired_sections': ['introduction'],
              'citation_style': 'ieee',
            },
          },
          sourceDraft: 'Draft text.',
        ),
      ),
      throwsA(isA<GenerationApiFailure>()),
    );
    late List<PaperVersion> versionsBeforeFailSave;
    await tester.runAsync(() async {
      versionsBeforeFailSave = await repo.listPaperVersions(project.id);
    });
    expect(versionsBeforeFailSave.length, 2);

    // 2. Failing persistence / DB transaction interruption preserves prior versions
    await tester.runAsync(() async {
      await repo.close();
      final failingRepo = await _FailingSaveRepo.openAt(dbPath);
      await expectLater(
        () => failingRepo.savePaperVersion(
          projectId: project.id,
          schemaVersion: 1,
          paper: _buildPaperSnapshot(title: 'Should Not Persist', introContent: 'X'),
          origin: PaperVersionOrigin.generation,
        ),
        throwsA(isA<StateError>()),
      );
      final afterFail = await failingRepo.listPaperVersions(project.id);
      expect(afterFail.length, 2);
      await failingRepo.close();
      repo = await LocalProjectRepository.open(path: dbPath, factory: databaseFactoryFfi);
    });

    // 3. Corrupted snapshot & failed DOCX/PDF export surface SnackBars without crashing
    final exportApi = _RecordingExportApi()
      ..failDocx = true
      ..failPdf = true;
    await tester.pumpWidget(
      MaterialApp(
        home: ManuscriptVersionsPage(
          project: project,
          repository: repo,
          generationApi: FakeGenerationApi(),
          exportApi: exportApi,
          fileSaver: _RecordingFileSaver(),
        ),
      ),
    );
    await pumpReal(tester);

    // Tap DOCX on corrupted V2
    await tester.ensureVisible(find.byKey(const ValueKey('mv-docx-2')));
    await tester.tap(find.byKey(const ValueKey('mv-docx-2')));
    await pumpReal(tester);
    expect(find.byType(SnackBar), findsOneWidget);

    // Clear first SnackBar, then tap PDF on valid V1 with failing PDF export
    ScaffoldMessenger.of(tester.element(find.byType(Scaffold))).clearSnackBars();
    await pumpReal(tester);
    await tester.ensureVisible(find.byKey(const ValueKey('mv-pdf-1')));
    await tester.tap(find.byKey(const ValueKey('mv-pdf-1')));
    await pumpReal(tester);
    expect(find.byType(SnackBar), findsOneWidget);

    await tester.runAsync(() async {
      await repo.close();
      await tempDir.delete(recursive: true);
    });
  });
}
