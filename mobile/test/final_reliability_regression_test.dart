import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:resbud_mobile/data/local_project_repository.dart';
import 'package:resbud_mobile/features/export/docx_export_client.dart';
import 'package:resbud_mobile/features/generation/generation_models.dart';
import 'package:resbud_mobile/features/paper_editor/paper_editor_page.dart';
import 'package:resbud_mobile/features/project_input/project_input_page.dart';
import 'package:resbud_mobile/main.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

import 'helpers/fake_export_api.dart';
import 'helpers/fake_generation_api.dart';

class _ConfigurableSaveRepo extends LocalProjectRepository {
  _ConfigurableSaveRepo(super.database);
  Duration saveDelay = Duration.zero;
  bool failNextSave = false;

  static Future<_ConfigurableSaveRepo> openAt(String path) async {
    final base = await LocalProjectRepository.open(
      path: path,
      factory: databaseFactoryFfi,
    );
    return _ConfigurableSaveRepo(base.database);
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
    if (saveDelay > Duration.zero) {
      await Future<void>.delayed(saveDelay);
    }
    if (failNextSave) {
      failNextSave = false;
      throw StateError('Simulated SQLite transaction failure');
    }
    return super.savePaperVersion(
      projectId: projectId,
      schemaVersion: schemaVersion,
      paper: paper,
      origin: origin,
      metadata: metadata,
      manuscriptId: manuscriptId,
      versionTitle: versionTitle,
      generationStatus: generationStatus,
      generationType: generationType,
      paperFormat: paperFormat,
      citationStyle: citationStyle,
      sourceRevisionId: sourceRevisionId,
      userDescription: userDescription,
    );
  }
}

Uint8List _samplePng() => Uint8List.fromList([
  0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A,
  0x00, 0x00, 0x00, 0x0D, 0x49, 0x48, 0x44, 0x52,
  0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,
  0x08, 0x06, 0x00, 0x00, 0x00, 0x1F, 0x15, 0xC4,
  0x89, 0x00, 0x00, 0x00, 0x0A, 0x49, 0x44, 0x41,
  0x54, 0x78, 0x9C, 0x63, 0x00, 0x01, 0x00, 0x00,
  0x05, 0x00, 0x01, 0x0D, 0x0A, 0x2D, 0xB4, 0x00,
  0x00, 0x00, 0x00, 0x49, 0x45, 0x4E, 0x44, 0xAE,
  0x42, 0x60, 0x82,
]);

void main() {
  sqfliteFfiInit();
  late Directory tempDir;

  setUp(() async {
    tempDir = await Directory.systemTemp.createTemp('resbud_final_reg_');
  });

  tearDown(() async {
    if (await tempDir.exists()) {
      await tempDir.delete(recursive: true);
    }
  });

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

  testWidgets('Immediate persistence on generation survives Keep editing and app restart', (tester) async {
    setViewport(tester);
    final dbPath = '${tempDir.path}/persist.sqlite';
    var repo = (await tester.runAsync(
      () => LocalProjectRepository.open(path: dbPath, factory: databaseFactoryFfi),
    ))!;
    final project = (await tester.runAsync(() => repo.createProject(
      title: 'Immediate Save Study',
      projectContext: const {'creation_mode': 'manual'},
    )))!;

    await tester.pumpWidget(MaterialApp(
      home: ProjectInputPage(
        repository: repo,
        generationApi: FakeGenerationApi(),
        project: project,
        exportApi: FakePaperExportApi(),
        fileSaver: FakeDocxFileSaver(),
      ),
    ));
    await pumpReal(tester);

    await scrollTo(tester, find.byKey(const ValueKey('input-research_field')));
    await tester.enterText(find.byKey(const ValueKey('input-research_field')), 'Computer Science');
    await scrollTo(tester, find.byKey(const ValueKey('input-research_question')));
    await tester.enterText(find.byKey(const ValueKey('input-research_question')), 'Does paper persist on receipt?');
    await scrollTo(tester, find.byKey(const ValueKey('input-objectives')));
    await tester.enterText(find.byKey(const ValueKey('input-objectives')), 'Verify durability');
    await scrollTo(tester, find.byKey(const ValueKey('input-source_draft')));
    await tester.enterText(find.byKey(const ValueKey('input-source_draft')), 'Source material for persistence test.');
    await scrollTo(tester, find.byKey(const ValueKey('button-generate')));
    await tester.tap(find.byKey(const ValueKey('button-generate')));
    await pumpReal(tester, ticks: 25);

    expect(find.text('Keep editing'), findsOneWidget);
    await tester.tap(find.text('Keep editing'));
    await pumpReal(tester);

    // Simulate process close + DB reopen
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.runAsync(() => repo.close());
    repo = (await tester.runAsync(
      () => LocalProjectRepository.open(path: dbPath, factory: databaseFactoryFfi),
    ))!;

    final saved = (await tester.runAsync(() => repo.listSavedManuscripts()))!;
    expect(saved.length, 1);
    expect(saved.first.projectId, project.id);
    expect(saved.first.versionNumber, 1);
    await tester.runAsync(() => repo.close());
  });

  testWidgets('Failed generation persistence retains paper in memory and exposes Retry Save', (tester) async {
    setViewport(tester);
    final repo = (await tester.runAsync(
      () => _ConfigurableSaveRepo.openAt('${tempDir.path}/fail_gen_save.sqlite'),
    ))!;
    final project = (await tester.runAsync(() => repo.createProject(
      title: 'Failed DB Transaction Study',
      projectContext: const {'creation_mode': 'manual'},
    )))!;
    final prevVersion = (await tester.runAsync(() => repo.savePaperVersion(
      projectId: project.id,
      schemaVersion: 1,
      paper: {
        'schema_version': 1,
        'title': 'Previous Safe Snapshot',
        'abstract': 'Safe abstract.',
        'keywords': ['k1'],
        'sections': [{'id': 'introduction', 'heading': 'Intro', 'content': 'Original body', 'state': 'draft'}],
        'references': [],
        'review_warnings': [],
      },
      origin: PaperVersionOrigin.generation,
    )))!;
    final refreshedProj = (await tester.runAsync(() => repo.getProject(project.id)))!;
    repo.failNextSave = true;

    await tester.pumpWidget(MaterialApp(
      home: ProjectInputPage(
        repository: repo,
        generationApi: FakeGenerationApi(),
        project: refreshedProj,
        exportApi: FakePaperExportApi(),
        fileSaver: FakeDocxFileSaver(),
      ),
    ));
    await pumpReal(tester);

    await scrollTo(tester, find.byKey(const ValueKey('input-research_field')));
    await tester.enterText(find.byKey(const ValueKey('input-research_field')), 'Computer Science');
    await scrollTo(tester, find.byKey(const ValueKey('input-research_question')));
    await tester.enterText(find.byKey(const ValueKey('input-research_question')), 'Does failed DB preserve prior version?');
    await scrollTo(tester, find.byKey(const ValueKey('input-objectives')));
    await tester.enterText(find.byKey(const ValueKey('input-objectives')), 'Preserve old version');
    await scrollTo(tester, find.byKey(const ValueKey('input-source_draft')));
    await tester.enterText(find.byKey(const ValueKey('input-source_draft')), 'Source draft.');
    await scrollTo(tester, find.byKey(const ValueKey('button-generate')));
    await tester.tap(find.byKey(const ValueKey('button-generate')));
    await pumpReal(tester, ticks: 25);

    expect(find.text('Retry Save'), findsOneWidget);
    var current = await tester.runAsync(() => repo.getCurrentPaperVersion(project.id));
    expect(current?.id, prevVersion.id);

    await tester.tap(find.text('Retry Save'));
    await pumpReal(tester, ticks: 25);

    final versions = (await tester.runAsync(() => repo.listPaperVersions(project.id)))!;
    expect(versions.length, 2);
    await tester.runAsync(() => repo.close());
  });

  testWidgets('Editor save race keeps Unsaved badge when typing in flight & regen preserves other sections', (tester) async {
    setViewport(tester);
    final repo = (await tester.runAsync(
      () => _ConfigurableSaveRepo.openAt('${tempDir.path}/editor_race.sqlite'),
    ))!;
    final proj = (await tester.runAsync(() => repo.createProject(
      title: 'Race & Regen Study',
      projectContext: const {
        'title': 'Race & Regen Study',
        'research_field': 'CS',
        'research_question': 'Q?',
        'objectives': ['O1'],
        'claimed_contribution': 'C',
        'methodology_status': 'not_available',
        'dataset_or_materials_status': 'not_available',
        'results_status': 'not_collected',
        'limitations_status': 'not_identified',
        'references': [],
        'preferences': {'target_word_count': 1500, 'desired_sections': ['introduction', 'methodology'], 'citation_style': 'ieee'},
      },
      sourceDraft: 'Draft',
    )))!;
    final v1 = (await tester.runAsync(() => repo.savePaperVersion(
      projectId: proj.id,
      schemaVersion: 1,
      paper: {
        'schema_version': 1,
        'title': 'Race & Regen Study',
        'abstract': 'Abs',
        'keywords': ['k1'],
        'sections': [
          {'id': 'introduction', 'heading': '1. Introduction', 'content': 'Intro original', 'state': 'draft'},
          {'id': 'methodology', 'heading': '2. Methodology', 'content': 'Method original', 'state': 'draft'},
        ],
        'references': [],
        'review_warnings': [],
      },
      origin: PaperVersionOrigin.generation,
    )))!;

    repo.saveDelay = const Duration(milliseconds: 120);
    await tester.pumpWidget(MaterialApp(
      home: PaperEditorPage(
        repository: repo,
        generationApi: FakeGenerationApi(),
        project: proj,
        initialVersion: v1,
        exportApi: FakePaperExportApi(),
        fileSaver: FakeDocxFileSaver(),
        enableAutosaveTimer: false,
      ),
    ));
    await pumpReal(tester);

    // 1. In-flight save race check
    await scrollTo(tester, find.byKey(const ValueKey('section-content-introduction')));
    await tester.enterText(find.byKey(const ValueKey('section-content-introduction')), 'First edit during save');
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('button-save-edits')));
    await tester.pump(const Duration(milliseconds: 20));
    await tester.enterText(find.byKey(const ValueKey('section-content-introduction')), 'Newer edit in flight');
    await tester.pump();
    await pumpReal(tester, ticks: 15);

    expect(tester.widget<Text>(find.byKey(const ValueKey('save-status-badge'))).data, 'Unsaved');

    // 2. Section regeneration preserves unsaved methodology edits
    repo.saveDelay = Duration.zero;
    await scrollTo(tester, find.byKey(const ValueKey('section-content-methodology')));
    await tester.enterText(find.byKey(const ValueKey('section-content-methodology')), 'UNSAVED METHOD EDIT');
    await tester.pump();
    await scrollTo(tester, find.byKey(const ValueKey('button-regen-introduction')));
    await tester.tap(find.byKey(const ValueKey('button-regen-introduction')));
    await pumpReal(tester);
    await tester.tap(find.text('Generate proposal'));
    await pumpReal(tester, ticks: 15);
    await tester.tap(find.text('Accept replacement'));
    await pumpReal(tester);

    final versions = (await tester.runAsync(() => repo.listPaperVersions(proj.id)))!;
    final latestSections = versions.last.paper['sections'] as List;
    expect((latestSections[1] as Map)['content'], 'UNSAVED METHOD EDIT');
    await tester.runAsync(() => repo.close());
  });

  test('Schema v3 -> v4 migration, 3-image hydration, partially_complete status, & export sanitization', () async {
    final dbPath = '${tempDir.path}/migrate_v3_v4.sqlite';
    final v3Db = await databaseFactoryFfi.openDatabase(
      dbPath,
      options: OpenDatabaseOptions(
        version: 3,
        onCreate: (db, _) async {
          await db.execute('''
            CREATE TABLE projects (
              id TEXT PRIMARY KEY NOT NULL,
              title TEXT NOT NULL,
              project_context_json TEXT NOT NULL,
              source_draft TEXT NOT NULL,
              original_draft TEXT NOT NULL DEFAULT '',
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              current_paper_version_id TEXT
            )
          ''');
          await db.execute('''
            CREATE TABLE paper_versions (
              id TEXT PRIMARY KEY NOT NULL,
              project_id TEXT NOT NULL,
              version_number INTEGER NOT NULL,
              schema_version INTEGER NOT NULL,
              paper_json TEXT NOT NULL,
              created_at TEXT NOT NULL,
              origin TEXT NOT NULL,
              metadata_json TEXT
            )
          ''');
          await db.execute('''
            CREATE TABLE database_meta (id INTEGER PRIMARY KEY, schema_version INTEGER NOT NULL)
          ''');
          await db.execute('''
            CREATE TABLE project_figures (
              id TEXT NOT NULL,
              project_id TEXT NOT NULL,
              figure_number INTEGER NOT NULL DEFAULT 1,
              filename TEXT NOT NULL,
              mime_type TEXT NOT NULL,
              width INTEGER NOT NULL DEFAULT 0,
              height INTEGER NOT NULL DEFAULT 0,
              file_size INTEGER NOT NULL DEFAULT 0,
              caption TEXT NOT NULL,
              alt_text TEXT NOT NULL DEFAULT '',
              placement TEXT NOT NULL DEFAULT 'column_width',
              section_id TEXT,
              storage_key TEXT NOT NULL,
              created_at TEXT NOT NULL,
              PRIMARY KEY (project_id, id)
            )
          ''');
          await db.execute('CREATE TABLE project_image_blobs (storage_key TEXT PRIMARY KEY NOT NULL, image_bytes BLOB NOT NULL)');
          await db.insert('database_meta', {'id': 1, 'schema_version': 3});
        },
      ),
    );
    await v3Db.close();

    var repo = await LocalProjectRepository.open(path: dbPath, factory: databaseFactoryFfi);
    final cols = (await repo.database.rawQuery("PRAGMA table_info('project_figures')")).map((r) => r['name']).toSet();
    expect(cols, containsAll(['category', 'title', 'target_anchor', 'placement_status']));

    final png = _samplePng();
    final proj = await repo.createProject(
      title: 'Three Figures Study',
      projectContext: {
        'creation_mode': 'document',
        'figures': [
          {'id': 'fig_1', 'name': 'f1.png', 'caption': 'Fig 1', 'category': 'architecture_diagram', 'bytes': png},
          {'id': 'fig_2', 'name': 'f2.png', 'caption': 'Fig 2', 'category': 'graph', 'bytes': png},
          {'id': 'fig_3', 'name': 'f3.png', 'caption': 'Fig 3', 'category': 'screenshot', 'bytes': png},
        ],
      },
      sourceDraft: 'Draft',
    );
    await repo.savePaperVersion(
      projectId: proj.id,
      schemaVersion: 1,
      paper: {
        'schema_version': 1,
        'title': 'Partial Draft Paper',
        'abstract': 'Abs',
        'keywords': ['k1'],
        'sections': [{'id': 'introduction', 'heading': 'Intro', 'content': 'Body', 'state': 'draft'}],
        'references': [],
        'review_warnings': [],
        'include_review_notes_appendix': true,
      },
      origin: PaperVersionOrigin.generation,
      metadata: const {'completion_status': 'partially_complete'},
    );

    await repo.close();
    repo = await LocalProjectRepository.open(path: dbPath, factory: databaseFactoryFfi);

    final hydrated = await repo.listHydratedProjectFigures(proj.id);
    expect(hydrated.length, 3);
    expect(hydrated.every((f) => f.cachedBytes != null && f.cachedBytes!.isNotEmpty), isTrue);
    expect(hydrated.first.category, 'architecture_diagram');

    final saved = await repo.listSavedManuscripts();
    expect(saved.single.isUnfinishedDraft, isTrue);

    // Export client strips include_review_notes_appendix from JSON body while keeping query param
    late Map<String, Object?> sentBody;
    late Uri sentUri;
    final mockHttp = MockClient((req) async {
      sentUri = req.url;
      sentBody = Map<String, Object?>.from(jsonDecode(req.body) as Map);
      return http.Response.bytes(Uint8List.fromList([0x50, 0x4B, 0x03, 0x04]), 200);
    });
    final exportClient = DocxExportApiClient(
      baseUri: Uri.parse('https://resbud-api.onrender.com'),
      client: mockHttp,
    );
    final payload = PaperDraftPayload.fromJson(saved.single.rawPaper);
    await exportClient.exportDocx(payload, includeReviewNotesAppendix: true);
    expect(sentUri.queryParameters['include_review_notes_appendix'], 'true');
    expect(sentBody.containsKey('include_review_notes_appendix'), isFalse);

    await repo.close();
  });

  testWidgets('My Papers opens historical v1 rather than current v2 & restore updates ProjectInputPage badge', (tester) async {
    setViewport(tester);
    final repo = (await tester.runAsync(
      () => LocalProjectRepository.open(path: '${tempDir.path}/history.sqlite', factory: databaseFactoryFfi),
    ))!;
    final proj = (await tester.runAsync(() => repo.createProject(
      title: 'History Study',
      projectContext: const {'creation_mode': 'document'},
    )))!;
    final v1 = (await tester.runAsync(() => repo.savePaperVersion(
      projectId: proj.id,
      schemaVersion: 1,
      paper: {
        'schema_version': 1,
        'title': 'History v1 Title',
        'abstract': 'Abs1',
        'keywords': ['k1'],
        'sections': [{'id': 'introduction', 'heading': 'Intro', 'content': 'V1 content', 'state': 'draft'}],
        'references': [],
        'review_warnings': [],
      },
      origin: PaperVersionOrigin.generation,
    )))!;
    final v2 = (await tester.runAsync(() => repo.savePaperVersion(
      projectId: proj.id,
      schemaVersion: 1,
      paper: {
        'schema_version': 1,
        'title': 'History v2 Title',
        'abstract': 'Abs2',
        'keywords': ['k1'],
        'sections': [{'id': 'introduction', 'heading': 'Intro', 'content': 'V2 content', 'state': 'draft'}],
        'references': [],
        'review_warnings': [],
      },
      origin: PaperVersionOrigin.manualEdit,
    )))!;
    expect(v1.versionNumber, 1);
    expect(v2.versionNumber, 2);

    final refreshed = (await tester.runAsync(() => repo.getProject(proj.id)))!;
    await tester.pumpWidget(MaterialApp(
      home: ProjectInputPage(
        repository: repo,
        generationApi: FakeGenerationApi(),
        project: refreshed,
        exportApi: FakePaperExportApi(),
        fileSaver: FakeDocxFileSaver(),
      ),
    ));
    await pumpReal(tester);

    await scrollTo(tester, find.text('Active: v2'));
    expect(find.text('Active: v2'), findsOneWidget);
    await scrollTo(tester, find.byKey(const ValueKey('button-restore-version-1')));
    await tester.tap(find.byKey(const ValueKey('button-restore-version-1')));
    await pumpReal(tester);
    await tester.tap(find.text('Restore'));
    await pumpReal(tester);

    await scrollTo(tester, find.text('Active: v3'));
    expect(find.text('Active: v3'), findsOneWidget);

    // Verify My Papers discovery after restart shows latest manuscript cleanly & recovers history
    await tester.pumpWidget(
      ResbudApp(
        repository: repo,
        generationApi: FakeGenerationApi(),
        exportApi: FakePaperExportApi(),
        fileSaver: FakeDocxFileSaver(),
      ),
    );
    await pumpReal(tester, ticks: 20);
    await tester.tap(find.byKey(const ValueKey('tab-my-papers')));
    await pumpReal(tester, ticks: 20);
    expect(find.text('History v1 Title'), findsOneWidget);
    await tester.tap(find.text('Edit Manuscript'));
    await pumpReal(tester, ticks: 20);
    expect(find.text('V1 content'), findsOneWidget);

    await tester.runAsync(() => repo.close());
  });
}
