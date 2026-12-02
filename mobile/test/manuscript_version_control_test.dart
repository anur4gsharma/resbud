import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:resbud_mobile/data/local_project_repository.dart';
import 'package:resbud_mobile/data/project_figure.dart';
import 'package:resbud_mobile/features/export/docx_export_client.dart';
import 'package:resbud_mobile/features/export/figure_export_resolver.dart';
import 'package:resbud_mobile/features/generation/generation_models.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

class _RecordingExportApi implements PaperExportApi {
  PaperDraftPayload? lastDocxDraft;
  String? lastDocxLayout;
  PaperDraftPayload? lastPdfDraft;
  String? lastPdfLayout;

  @override
  Future<DocxExportResult> exportDocx(
    PaperDraftPayload paper, {
    String? layout,
    bool? includeReviewNotesAppendix,
  }) async {
    lastDocxDraft = paper;
    lastDocxLayout = layout;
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
    lastPdfDraft = paper;
    lastPdfLayout = layout;
    return PdfExportResult(
      bytes: Uint8List.fromList(utf8.encode('%PDF-1.4\n')),
      suggestedFilename: '${paper.title}.pdf',
    );
  }
}

Uint8List _samplePng(int markerByte) => Uint8List.fromList([
  0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a,
  0x00, 0x00, 0x00, 0x0d, 0x49, 0x48, 0x44, 0x52,
  markerByte, 0x00, 0x00, 0x01,
]);

Map<String, Object?> _makePaperMap({
  required String title,
  required String sectionText,
  String template = 'ieee_conference',
  String layout = 'two_column_academic',
  List<Map<String, Object?>> figures = const [],
  List<Map<String, Object?>> references = const [],
}) => {
  'schema_version': 1,
  'title': title,
  'abstract': 'Abstract for $title.',
  'keywords': ['forecasting', 'urban heat'],
  'document_template': template,
  'page_layout': layout,
  'authors': [
    {'id': 'a1', 'name': 'Ada Lovelace', 'order': 1, 'affiliation_ids': ['aff1']},
  ],
  'affiliations': [
    {'id': 'aff1', 'institution': 'Analytical Engine Lab', 'city': 'London', 'country': 'UK'},
  ],
  'sections': [
    {
      'id': 'methodology',
      'heading': 'Methodology',
      'content': sectionText,
      'state': 'draft',
    },
  ],
  'figures': figures,
  'references': references,
  'review_warnings': const <Object?>[],
};

void main() {
  sqfliteFfiInit();

  test('consecutive version numbering, generation types, immutability, and restart persistence', () async {
    final tempDir = await Directory.systemTemp.createTemp('resbud_vc_test_');
    final dbPath = '${tempDir.path}/vc.sqlite';
    var repo = await LocalProjectRepository.open(path: dbPath, factory: databaseFactoryFfi);

    final project = await repo.createProject(
      title: 'Urban Heat Risk Forecasting',
      projectContext: {'research_field': 'Climate Informatics'},
      sourceDraft: 'Initial notes on urban heat island forecasting.',
    );

    final v1 = await repo.savePaperVersion(
      projectId: project.id,
      schemaVersion: 1,
      paper: _makePaperMap(
        title: 'Urban Heat Risk Forecasting v1',
        sectionText: r'Model uses $$T_t = \alpha T_{t-1} + \epsilon_t$$ [1].',
        references: [{'id': 'ref_1', 'text': 'J. Oke, "Urban Climates", 2017.'}],
      ),
      origin: PaperVersionOrigin.generation,
      generationType: PaperGenerationType.initialGeneration,
      paperFormat: 'ieee_conference',
      sourceRevisionId: 'rev_1',
    );
    expect(v1.versionNumber, 1);
    expect(v1.generationType, PaperGenerationType.initialGeneration);
    expect(v1.manuscriptId, project.id);

    final v2 = await repo.savePaperVersion(
      projectId: project.id,
      schemaVersion: 1,
      paper: _makePaperMap(
        title: 'Urban Heat Risk Forecasting v2',
        sectionText: 'Regenerated with additional research material.',
      ),
      origin: PaperVersionOrigin.generation,
      generationType: PaperGenerationType.sourceUpdatedGeneration,
      paperFormat: 'ieee_conference',
      sourceRevisionId: 'rev_2',
    );
    expect(v2.versionNumber, 2);
    expect(v2.generationType, PaperGenerationType.sourceUpdatedGeneration);

    final v3 = await repo.savePaperVersion(
      projectId: project.id,
      schemaVersion: 1,
      paper: _makePaperMap(
        title: 'Urban Heat Risk Forecasting v3',
        sectionText: 'Accepted section regeneration for methodology.',
      ),
      origin: PaperVersionOrigin.sectionAcceptance,
      generationType: PaperGenerationType.sectionRegeneration,
      paperFormat: 'ieee_conference',
      sourceRevisionId: 'rev_2',
    );
    expect(v3.versionNumber, 3);
    expect(v3.generationType, PaperGenerationType.sectionRegeneration);

    final v4 = await repo.savePaperVersion(
      projectId: project.id,
      schemaVersion: 1,
      paper: _makePaperMap(
        title: 'Urban Heat Risk Forecasting v4',
        sectionText: 'Revised IEEEtran generation.',
        template: 'ieeetran_research_article',
      ),
      origin: PaperVersionOrigin.generation,
      generationType: PaperGenerationType.formatRegeneration,
      paperFormat: 'ieeetran_research_article',
      sourceRevisionId: 'rev_2',
    );
    expect(v4.versionNumber, 4);
    expect(v4.generationType, PaperGenerationType.formatRegeneration);

    // Restore v1 -> must create v5 without mutating v1
    final v5 = await repo.restorePaperVersion(projectId: project.id, targetVersionId: v1.id);
    expect(v5.versionNumber, 5);
    expect(v5.metadata?['restored_from_version_id'], v1.id);

    // Simulate full application restart
    await repo.close();
    repo = await LocalProjectRepository.open(path: dbPath, factory: databaseFactoryFfi);

    final versions = await repo.listPaperVersions(project.id);
    expect(versions.map((v) => v.versionNumber).toList(), [1, 2, 3, 4, 5]);
    expect(versions[0].paper['title'], 'Urban Heat Risk Forecasting v1');
    expect(versions[0].paper['sections'].toString(), contains(r'T_t = \alpha T_{t-1}'));
    expect(versions[0].paper['references'].toString(), contains('Urban Climates'));
    expect(versions[3].paperFormat, 'ieeetran_research_article');

    await repo.close();
    await tempDir.delete(recursive: true);
  });

  test('historical figure preservation and exporting specific older versions', () async {
    final tempDir = await Directory.systemTemp.createTemp('resbud_vc_export_');
    final repo = await LocalProjectRepository.open(
      path: '${tempDir.path}/vc_export.sqlite',
      factory: databaseFactoryFfi,
    );

    final project = await repo.createProject(
      title: 'Figure History Project',
      projectContext: const {},
      sourceDraft: 'Draft notes.',
    );

    final figV1Input = ProjectFigure(
      id: 'fig-v1-id',
      projectId: project.id,
      figureNumber: 1,
      filename: 'fig_v1.png',
      mimeType: 'image/png',
      width: 400,
      height: 300,
      fileSize: _samplePng(0x11).length,
      caption: 'Original v1 architecture',
      storageKey: '${project.id}_fig_v1',
      cachedBytes: _samplePng(0x11),
      createdAt: DateTime.now().toUtc(),
    );
    await repo.saveProjectFigures(project.id, [figV1Input]);
    final figV1 = (await repo.listProjectFigures(project.id)).first;

    final v1DataUri = ProjectFigure.formatDataUri('image/png', _samplePng(0x11));
    final v1 = await repo.savePaperVersion(
      projectId: project.id,
      schemaVersion: 1,
      paper: _makePaperMap(
        title: 'Paper Version One',
        sectionText: 'As shown in ![Original v1 architecture](${figV1.id}).',
        template: 'ieee_conference',
        layout: 'two_column_academic',
        figures: [
          {
            'id': figV1.id,
            'figure_id': figV1.figureId,
            'filename': figV1.filename,
            'caption': figV1.caption,
            'storage_key': figV1.storageKey,
            'data_uri': v1DataUri,
            'figure_order': 1,
            'column_span': 'column_width',
          },
        ],
      ),
      origin: PaperVersionOrigin.generation,
      paperFormat: 'ieee_conference',
    );

    // Replace/delete v1 figure in live project and create v2
    await repo.deleteProjectFigure(project.id, figV1.id);
    // Blob referenced by v1 must still exist!
    final preservedBytes = await repo.getFigureBytes(figV1.storageKey);
    expect(preservedBytes, isNotNull);

    final figV2Input = ProjectFigure(
      id: 'fig-v2-id',
      projectId: project.id,
      figureNumber: 1,
      filename: 'fig_v2.png',
      mimeType: 'image/png',
      width: 400,
      height: 300,
      fileSize: _samplePng(0x22).length,
      caption: 'Replaced v2 architecture',
      storageKey: '${project.id}_fig_v2',
      cachedBytes: _samplePng(0x22),
      createdAt: DateTime.now().toUtc(),
    );
    await repo.saveProjectFigures(project.id, [figV2Input]);
    final figV2 = (await repo.listProjectFigures(project.id)).first;
    final v2 = await repo.savePaperVersion(
      projectId: project.id,
      schemaVersion: 1,
      paper: _makePaperMap(
        title: 'Paper Version Two',
        sectionText: 'Updated ![Replaced v2 architecture](${figV2.id}).',
        template: 'default',
        layout: 'single_column',
      ),
      origin: PaperVersionOrigin.generation,
      paperFormat: 'default',
    );
    expect(v2.versionNumber, 2);

    // Export specific older version v1 as DOCX and PDF
    final exportApi = _RecordingExportApi();
    await exportPaperVersionDocx(repository: repo, exportApi: exportApi, versionId: v1.id);
    await exportPaperVersionPdf(repository: repo, exportApi: exportApi, versionId: v1.id);

    expect(exportApi.lastDocxDraft?.title, 'Paper Version One');
    expect(exportApi.lastDocxLayout, 'two_column_academic');
    expect(exportApi.lastDocxDraft?.sections.first.content, contains(v1DataUri));

    expect(exportApi.lastPdfDraft?.title, 'Paper Version One');
    expect(exportApi.lastPdfLayout, 'two_column_academic');
    expect(exportApi.lastPdfDraft?.sections.first.content, contains(v1DataUri));

    await repo.close();
    await tempDir.delete(recursive: true);
  });

  test('failed transaction preserves prior version and v5->v6 migration preserves data', () async {
    final tempDir = await Directory.systemTemp.createTemp('resbud_vc_mig_');
    final dbPath = '${tempDir.path}/mig.sqlite';

    // Create a v5 database manually and insert a project + version + orphaned pointer
    final rawDb = await databaseFactoryFfi.openDatabase(
      dbPath,
      options: OpenDatabaseOptions(
        version: 5,
        onCreate: (db, _) async {
          await db.execute('''
            CREATE TABLE projects (
              id TEXT PRIMARY KEY NOT NULL,
              title TEXT NOT NULL,
              project_context_json TEXT NOT NULL,
              source_draft TEXT NOT NULL,
              original_draft TEXT NOT NULL,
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
            CREATE TABLE database_meta (
              id INTEGER PRIMARY KEY CHECK (id = 1),
              schema_version INTEGER NOT NULL
            )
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
              category TEXT NOT NULL DEFAULT 'other',
              title TEXT,
              target_anchor TEXT,
              placement_rationale TEXT,
              preferred_placement TEXT NOT NULL DEFAULT 'after_paragraph',
              referenced_in_text INTEGER NOT NULL DEFAULT 0,
              placement_status TEXT NOT NULL DEFAULT 'unplaced',
              figure_id TEXT,
              asset_id TEXT,
              placement_priority TEXT NOT NULL DEFAULT 'medium',
              figure_group_id TEXT,
              panel_label TEXT,
              source_provenance TEXT NOT NULL DEFAULT 'user_upload',
              approval_status TEXT NOT NULL DEFAULT 'pending',
              analysis_confidence REAL,
              storage_key TEXT NOT NULL,
              created_at TEXT NOT NULL,
              PRIMARY KEY (project_id, id)
            )
          ''');
          await db.execute('''
            CREATE TABLE project_image_blobs (
              storage_key TEXT PRIMARY KEY NOT NULL,
              image_bytes BLOB NOT NULL
            )
          ''');
          await db.insert('database_meta', {'id': 1, 'schema_version': 5});
          await db.insert('projects', {
            'id': 'p1',
            'title': 'Legacy Project',
            'project_context_json': '{}',
            'source_draft': 'Legacy draft',
            'original_draft': 'Legacy draft',
            'created_at': '2026-11-01T00:00:00Z',
            'updated_at': '2026-11-01T00:00:00Z',
            'current_paper_version_id': 'missing-orphan-id',
          });
          await db.insert('paper_versions', {
            'id': 'v1-legacy',
            'project_id': 'p1',
            'version_number': 1,
            'schema_version': 1,
            'paper_json': jsonEncode(_makePaperMap(title: 'Legacy Paper', sectionText: 'Body')),
            'created_at': '2026-11-01T00:00:00Z',
            'origin': 'generation',
          });
        },
      ),
    );
    await rawDb.close();

    // Reopen through LocalProjectRepository -> triggers v5 -> v6 migration
    final repo = await LocalProjectRepository.open(path: dbPath, factory: databaseFactoryFfi);
    final migratedProject = await repo.getProject('p1');
    expect(migratedProject?.currentPaperVersionId, 'v1-legacy');

    final versions = await repo.listPaperVersions('p1');
    expect(versions, hasLength(1));
    expect(versions.first.generationType, PaperGenerationType.initialGeneration);
    expect(versions.first.manuscriptId, 'p1');

    // Failed save against non-existent project must not affect p1
    await expectLater(
      repo.savePaperVersion(
        projectId: 'non-existent-project',
        schemaVersion: 1,
        paper: _makePaperMap(title: 'Fail', sectionText: 'Fail'),
        origin: PaperVersionOrigin.generation,
      ),
      throwsStateError,
    );
    expect((await repo.listPaperVersions('p1')).length, 1);

    await repo.close();
    await tempDir.delete(recursive: true);
  });

  test('chunked SUBSTR hydration reads >2.5MB paper_json rows safely without CursorWindow overflow', () async {
    final tempDir = await Directory.systemTemp.createTemp('resbud_vc_large_');
    final repo = await LocalProjectRepository.open(
      path: '${tempDir.path}/vc_large.sqlite',
      factory: databaseFactoryFfi,
    );
    final project = await repo.createProject(
      title: 'Large Figure Snapshot Project',
      projectContext: const {},
      sourceDraft: 'Draft.',
    );

    // 2.5 MB payload (exceeds Android 2MB SQLite CursorWindow limit)
    final largeContent = 'A' * 2500000;
    final saved = await repo.savePaperVersion(
      projectId: project.id,
      schemaVersion: 1,
      paper: _makePaperMap(
        title: 'Large Paper',
        sectionText: largeContent,
      ),
      origin: PaperVersionOrigin.generation,
      generationType: PaperGenerationType.initialGeneration,
    );

    final versions = await repo.listPaperVersions(project.id);
    expect(versions, hasLength(1));
    expect(((versions.first.paper['sections'] as List).first as Map)['content'], largeContent);

    final byId = await repo.getPaperVersion(saved.id);
    expect(((byId!.paper['sections'] as List).first as Map)['content'], largeContent);

    final current = await repo.getCurrentPaperVersion(project.id);
    expect(((current!.paper['sections'] as List).first as Map)['content'], largeContent);

    final savedList = await repo.listSavedManuscripts();
    expect(savedList, hasLength(1));
    expect(savedList.first.paperTitle, 'Large Paper');

    final bySavedId = await repo.getSavedManuscript(saved.id);
    expect(bySavedId!.paperTitle, 'Large Paper');

    final restored = await repo.restorePaperVersion(
      projectId: project.id,
      targetVersionId: saved.id,
    );
    expect(restored.versionNumber, 2);
    expect(((restored.paper['sections'] as List).first as Map)['content'], largeContent);

    await repo.close();
    await tempDir.delete(recursive: true);
  });
}
