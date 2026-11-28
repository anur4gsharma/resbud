import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as p;
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

import 'package:resbud_mobile/data/auth_session_manager.dart';
import 'package:resbud_mobile/data/local_project_repository.dart';
import 'package:resbud_mobile/import/document_project_extractor.dart';
import 'package:resbud_mobile/import/source_document_importer.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUpAll(sqfliteFfiInit);

  group('Campaign regression fixes', () {
    test('DEF-002: SourceDocumentImporter handles ASCII85+Flate and image-heavy PDFs cleanly', () {
      const importer = SourceDocumentImporter();
      const extractor = DocumentProjectExtractor();

      final benchPdf = File(
        '../test_assets/campaign_fixtures/documents/paper8_benchmark_report.pdf',
      );
      if (benchPdf.existsSync()) {
        final imported = importer.importBytes(
          fileName: 'paper8_benchmark_report.pdf',
          bytes: benchPdf.readAsBytesSync(),
          allowPdf: true,
        );
        expect(imported.format, 'pdf');
        expect(imported.text, contains('Technical Appendix'));
        expect(imported.text, contains('88.5%'));

        final extracted = extractor.extract(
          fileName: 'paper8_benchmark_report.pdf',
          rawText: imported.text,
        );
        expect(extracted.title, isNotEmpty);
        expect(extracted.title.contains('==='), isFalse);
      }

      final sarkarPdf = File('../format_specifier_papers/resbud-sarkarsetu.pdf');
      if (sarkarPdf.existsSync()) {
        final imported = importer.importBytes(
          fileName: 'resbud-sarkarsetu.pdf',
          bytes: sarkarPdf.readAsBytesSync(),
          allowPdf: true,
        );
        expect(imported.format, 'pdf');
        expect(imported.text.length, lessThan(maxImportedTextCharacters));
        expect(imported.text.trim(), isNotEmpty);
      }
    });

    test('DocumentProjectExtractor ignores underline divider lines as document titles', () {
      const extractor = DocumentProjectExtractor();
      const rawText = '==================\nReal Study Title\n\nAbstract\nWe evaluate retrieval systems.';
      final extracted = extractor.extract(fileName: 'notes.txt', rawText: rawText);
      expect(extracted.title, 'Real Study Title');
    });

    test('DEF-001: AuthSessionManager flags malformed non-JWT tokens instead of valid', () async {
      final tempDir = await Directory.systemTemp.createTemp('resbud-auth-reg-');
      addTearDown(() => tempDir.delete(recursive: true));
      final repo = await LocalProjectRepository.open(
        path: p.join(tempDir.path, 'auth.sqlite'),
        factory: databaseFactoryFfi,
      );
      addTearDown(repo.close);

      await repo.setSetting('session_bearer_token', 'not-a-jwt-token');
      final manager = AuthSessionManager(repo);
      await manager.initialize();

      expect(manager.hasToken, isTrue);
      expect(manager.isMalformed, isTrue);
      expect(manager.isValid, isFalse);
    });

    test('DEF-001/DEF-007: SavedManuscript maps default template, APA 7th, and non-empty missing_sections', () async {
      final tempDir = await Directory.systemTemp.createTemp('resbud-ms-reg-');
      addTearDown(() => tempDir.delete(recursive: true));
      final repo = await LocalProjectRepository.open(
        path: p.join(tempDir.path, 'ms.sqlite'),
        factory: databaseFactoryFfi,
      );
      addTearDown(repo.close);

      final context = <String, Object?>{
        'title': 'Offline SQLite Evaluation',
        'research_question': 'How do WAL transactions affect mobile durability?',
        'preferences': <String, Object?>{
          'document_template': 'default',
          'citation_style': 'apa_7',
          'authors': <Object?>[
            <String, Object?>{'name': 'Alice Smith'},
            <String, Object?>{'name': 'Bob Lee'},
          ],
        },
      };
      final project = await repo.createProject(
        title: 'Offline SQLite Evaluation',
        projectContext: context,
      );

      final rawPaper = <String, Object?>{
        'schema_version': 1,
        'title': 'Offline SQLite Evaluation',
        'abstract': 'Evaluation of WAL durability.',
        'keywords': <String>['sqlite', 'local-first'],
        'sections': <Object?>[
          <String, Object?>{
            'id': 'sec_1',
            'heading': 'Introduction',
            'content': 'Mobile apps store state locally.',
            'state': 'draft',
          },
        ],
        'references': <Object?>[],
        'generation_meta': <String, Object?>{
          'missing_sections': <String>[],
        },
      };

      await repo.savePaperVersion(
        projectId: project.id,
        schemaVersion: 1,
        paper: rawPaper,
        origin: PaperVersionOrigin.generation,
      );

      final saved = await repo.listSavedManuscripts();
      expect(saved, hasLength(1));
      expect(saved.single.paperFormat, 'Academic Standard');
      expect(saved.single.citationStyle, 'APA 7th');
      expect(saved.single.authorCount, 2);
      expect(saved.single.isUnfinishedDraft, isFalse);
    });
  });
}
