import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

import '../../data/local_project_repository.dart';
import '../../data/project_figure.dart';
import '../export/docx_export_client.dart';
import '../export/docx_file_saver.dart';
import '../export/figure_export_resolver.dart';
import '../generation/generation_api_client.dart';
import '../generation/generation_models.dart';
import '../paper_editor/manuscript_versions_page.dart';
import '../paper_editor/paper_editor_page.dart';
import '../../import/source_document_importer.dart';
import '../../import/document_project_extractor.dart';
import '../../shared/design_tokens.dart';
import '../../shared/widgets/resbud_author_card.dart';
import 'author_affiliation_validator.dart';

typedef PickedSource = ({String name, Uint8List bytes});
typedef SourcePicker = Future<PickedSource?> Function();

enum GenerationPhase { ready, validating, generating, success, recoverableFailure }

enum _GenerationReviewAction { keepEditing, savePaper }

const _statusChoices = <String, List<String>>{
  'methodology_status': [
    'provided',
    'not_available',
    'not_applicable',
    'unknown',
  ],
  'dataset_or_materials_status': [
    'provided',
    'not_available',
    'not_applicable',
    'unknown',
  ],
  'results_status': [
    'provided',
    'not_collected',
    'not_available',
    'not_applicable',
    'unknown',
  ],
  'limitations_status': [
    'provided',
    'not_identified',
    'not_available',
    'not_applicable',
    'unknown',
  ],
};

const _statusDetails = <String, String>{
  'methodology_status': 'methodology',
  'dataset_or_materials_status': 'dataset_or_materials',
  'results_status': 'results',
  'limitations_status': 'limitations',
};

const _statusLabels = <String, String>{
  'provided': 'Provided',
  'not_collected': 'Not collected',
  'not_identified': 'Not identified',
  'not_available': 'Not available',
  'not_applicable': 'Not applicable',
  'unknown': 'Unknown / not supplied yet',
};

const _baseSections = <String>[
  'introduction',
  'related_work',
  'methodology',
  'results',
  'discussion',
  'conclusion',
];

class ProjectInputPage extends StatefulWidget {
  const ProjectInputPage({
    super.key,
    required this.repository,
    required this.generationApi,
    required this.project,
    this.sourcePicker,
    this.exportApi,
    this.fileSaver,
  });

  final LocalProjectRepository repository;
  final PaperGenerationApi generationApi;
  final LocalProject project;
  final SourcePicker? sourcePicker;
  final PaperExportApi? exportApi;
  final DocxFileSaver? fileSaver;

  @override
  State<ProjectInputPage> createState() => _ProjectInputPageState();
}

class _ProjectInputPageState extends State<ProjectInputPage> {
  final _formKey = GlobalKey<FormState>();
  final _scrollController = ScrollController();
  late LocalProject _currentProject;
  late final Map<String, TextEditingController> _controllers;
  late final Map<String, String> _statuses;
  late Future<List<PaperVersion>> _versions;
  late String _initialFingerprint;
  late final TextEditingController _customSectionsController;
  int _targetWordCount = 5000;
  String _citationStyle = 'user_supplied';
  String _pageLayout = 'single_column';
  String _documentTemplate = 'default';
  bool _includeReviewNotesAppendix = false;
  bool _includeIndexTerms = false;
  bool _preprintOverlayEnabled = false;
  final TextEditingController _arxivIdController = TextEditingController();
  final TextEditingController _arxivVersionController = TextEditingController();
  final TextEditingController _arxivSubjectController = TextEditingController();
  final TextEditingController _arxivDateController = TextEditingController();
  List<String> _desiredSections = List.of(_baseSections);
  bool _saving = false;
  bool _importing = false;
  bool _allowPop = false;
  GenerationPhase _generationPhase = GenerationPhase.ready;
  GenerationResult? _generationResult;
  GenerationApiFailure? _generationFailure;
  int _generationEpoch = 0;
  PaperVersion? _persistedVersionForResult;
  bool _manuscriptSaveFailed = false;
  String? _analysisWarningMessage;
  String? _importMessage;
  String? _importedSummaryDetails;
  bool _importError = false;
  String? _sectionError;
  final Map<String, String> _fieldErrors = {};
  bool _documentMode = false;
  ResearchAnalysisResponsePayload? _analysisResponse;
  bool _showAdditionalInfoInterface = false;
  bool _isAnalyzing = false;
  final Map<String, TextEditingController> _clarificationControllers = {};
  bool _clarificationsConfirmed = false;
  final List<({String name, int size})> _attachedFiles = [];
  final List<Map<String, dynamic>> _attachedFigures = [];
  final List<AuthorMetadataPayload> _authors = [];
  final List<AuthorAffiliationPayload> _affiliations = [];
  late final PaperExportApi _exportApi;
  late final DocxFileSaver _fileSaver;
  bool _isExporting = false;

  @override
  void initState() {
    super.initState();
    _currentProject = widget.project;
    _exportApi = widget.exportApi ??
        DocxExportApiClient.fromEnvironment(
          tokenProvider: () =>
              widget.repository.getSetting('session_bearer_token'),
        );
    _fileSaver = widget.fileSaver ?? LocalDocxFileSaver();
    final context = _currentProject.projectContext;
    _versions = widget.repository.listPaperVersions(_currentProject.id);
    final creationMode = context['creation_mode'];
    _documentMode = creationMode == 'document' ||
        (context['description'] != null &&
            (context['description'] as String).isNotEmpty &&
            _stringValue(context['research_question'], '').isEmpty);
    _controllers = {
      for (final key in [
        'title',
        'description',
        'research_field',
        'research_question',
        'objectives',
        'claimed_contribution',
        'methodology',
        'dataset_or_materials',
        'results',
        'limitations',
        'references',
        'source_draft',
      ])
        key: TextEditingController(
          text: _initialValue(key, context, widget.project),
        ),
    };
    _statuses = {
      for (final key in _statusChoices.keys)
        key: _stringValue(context[key], 'unknown'),
    };
    final preferences = context['preferences'];
    if (preferences is Map) {
      final count = preferences['target_word_count'];
      if (count is int && count >= 500 && count <= 8000) {
        _targetWordCount = count;
      }
      final citation = preferences['citation_style'];
      if (citation is String &&
          ['user_supplied', 'apa_7', 'ieee', 'other'].contains(citation)) {
        _citationStyle = citation;
      }
      final pageLayout = preferences['page_layout'];
      if (pageLayout is String &&
          ['single_column', 'two_column_academic'].contains(pageLayout)) {
        _pageLayout = pageLayout;
      }
      final docTemplate = preferences['document_template'];
      if (docTemplate is String &&
          ['default', 'ieee_conference', 'ieeetran_research_article'].contains(docTemplate)) {
        _documentTemplate = docTemplate;
      }
      final includeReviewNotes = preferences['include_review_notes_appendix'];
      if (includeReviewNotes is bool) {
        _includeReviewNotesAppendix = includeReviewNotes;
      }
      final includeIdxTerms = preferences['include_index_terms'];
      if (includeIdxTerms is bool) {
        _includeIndexTerms = includeIdxTerms;
      }
      final rawOverlay = preferences['preprint_overlay'];
      if (rawOverlay is Map) {
        _preprintOverlayEnabled = rawOverlay['enabled'] == true;
        _arxivIdController.text = (rawOverlay['arxiv_id'] as String?) ?? '';
        _arxivVersionController.text = (rawOverlay['version'] as String?) ?? '';
        _arxivSubjectController.text = (rawOverlay['subject_classification'] as String?) ?? '';
        _arxivDateController.text = (rawOverlay['submission_date'] as String?) ?? '';
      }
      final sections = preferences['desired_sections'];
      if (sections is List && sections.every((value) => value is String)) {
        _desiredSections = List<String>.from(sections);
      }
      final rawAuthors = preferences['authors'] ?? context['authors'];
      if (rawAuthors is List) {
        for (final item in rawAuthors) {
          if (item is Map) {
            try {
              _authors.add(AuthorMetadataPayload.fromJson(Map<String, Object?>.from(item)));
            } catch (_) {}
          }
        }
      }
      final rawAffils = preferences['affiliations'] ?? context['affiliations'];
      if (rawAffils is List) {
        for (final item in rawAffils) {
          if (item is Map) {
            try {
              _affiliations.add(AuthorAffiliationPayload.fromJson(Map<String, Object?>.from(item)));
            } catch (_) {}
          }
        }
      }
    }
    if (_authors.isEmpty && context['authors'] is List) {
      for (final item in context['authors'] as List) {
        if (item is Map) {
          try {
            _authors.add(AuthorMetadataPayload.fromJson(Map<String, Object?>.from(item)));
          } catch (_) {}
        }
      }
    }
    if (_affiliations.isEmpty && context['affiliations'] is List) {
      for (final item in context['affiliations'] as List) {
        if (item is Map) {
          try {
            _affiliations.add(AuthorAffiliationPayload.fromJson(Map<String, Object?>.from(item)));
          } catch (_) {}
        }
      }
    }
    final savedFigures = context['figures'];
    if (savedFigures is List) {
      for (final item in savedFigures) {
        if (item is Map) {
          _attachedFigures.add(Map<String, dynamic>.from(item));
        }
      }
    }
    _customSectionsController = TextEditingController(
      text: _desiredSections
          .where((section) => !_baseSections.contains(section))
          .join('\n'),
    );
    _initialFingerprint = _fingerprint();
    if (_attachedFigures.any((f) => f['bytes'] == null)) {
      _hydrateProjectFigures();
    }
  }

  Future<void> _hydrateProjectFigures() async {
    try {
      final hydrated = await widget.repository.listHydratedProjectFigures(_currentProject.id);
      if (!mounted || hydrated.isEmpty) return;
      final wasDirtyBeforeHydration = _isDirty;
      var updated = false;
      final byId = {for (final fig in hydrated) fig.id: fig};
      for (var i = 0; i < _attachedFigures.length; i++) {
        final item = _attachedFigures[i];
        final figId = item['id'] as String?;
        final stored = figId != null ? byId[figId] : null;
        if (stored == null) continue;
        final existingBytes = item['bytes'];
        if ((existingBytes == null || (existingBytes is Uint8List && existingBytes.isEmpty)) &&
            stored.cachedBytes != null &&
            stored.cachedBytes!.isNotEmpty) {
          item['bytes'] = stored.cachedBytes;
          item['base64'] = ProjectFigure.formatDataUri(stored.mimeType, stored.cachedBytes!);
          item['storage_key'] = stored.storageKey;
          item['mime_type'] = stored.mimeType;
          item['category'] = stored.category;
          updated = true;
        }
      }
      if (_attachedFigures.isEmpty) {
        for (final stored in hydrated) {
          _attachedFigures.add({
            'id': stored.id,
            'name': stored.filename,
            'caption': stored.caption,
            'description': stored.altText,
            'mime_type': stored.mimeType,
            'storage_key': stored.storageKey,
            'category': stored.category,
            if (stored.title != null) 'title': stored.title,
            if (stored.cachedBytes != null && stored.cachedBytes!.isNotEmpty) ...{
              'bytes': stored.cachedBytes,
              'base64': ProjectFigure.formatDataUri(stored.mimeType, stored.cachedBytes!),
            },
          });
          updated = true;
        }
      }
      if (updated && mounted) {
        setState(() {
          if (!wasDirtyBeforeHydration) {
            _initialFingerprint = _fingerprint();
          }
        });
      }
    } catch (e) {
      debugPrint('Failed to hydrate figures for project ${_currentProject.id}: $e');
    }
  }

  int _nextFigureNumber() {
    var maxNum = 0;
    for (final fig in _attachedFigures) {
      final id = fig['id']?.toString() ?? '';
      final match = RegExp(r'^fig_(\d+)$').firstMatch(id);
      if (match != null) {
        final numVal = int.tryParse(match.group(1)!) ?? 0;
        if (numVal > maxNum) maxNum = numVal;
      }
    }
    return maxNum >= _attachedFigures.length ? maxNum + 1 : _attachedFigures.length + 1;
  }

  static String _initialValue(
    String key,
    Map<String, Object?> context,
    LocalProject project,
  ) {
    if (key == 'title') return _stringValue(context[key], project.title);
    if (key == 'source_draft') return project.sourceDraft;
    if (key == 'description') return _stringValue(context[key], '');
    final value = context[key];
    if (value is List) {
      if (key == 'references') {
        return value
            .whereType<Map<Object?, Object?>>()
            .map((reference) => reference['text'])
            .whereType<String>()
            .join('\n');
      }
      return value.whereType<String>().join('\n');
    }
    return _stringValue(value, '');
  }

  static String _stringValue(Object? value, String fallback) =>
      value is String ? value : fallback;

  @override
  void dispose() {
    _scrollController.dispose();
    for (final controller in _controllers.values) {
      controller.dispose();
    }
    for (final controller in _clarificationControllers.values) {
      controller.dispose();
    }
    _customSectionsController.dispose();
    _arxivIdController.dispose();
    _arxivVersionController.dispose();
    _arxivSubjectController.dispose();
    _arxivDateController.dispose();
    super.dispose();
  }

  String _fingerprint() => [
    for (final entry in _controllers.entries)
      '${entry.key}:${entry.value.text}',
    for (final entry in _statuses.entries) '${entry.key}:${entry.value}',
    '$_targetWordCount',
    _citationStyle,
    _pageLayout,
    _documentTemplate,
    _desiredSections.join(','),
    _customSectionsController.text,
    _authors.map((a) => '${a.name}:${a.email}:${a.order}:${a.affiliationIds.join(",")}').join(';'),
    _affiliations.map((a) => '${a.id}:${a.institution}:${a.department}').join(';'),
    _attachedFigures.map((f) => '${f['id']}:${f['caption']}:${f['placement']}').join(','),
  ].join('|');

  bool get _isDirty => _fingerprint() != _initialFingerprint;

  List<String> get _requestedSections => [
    ..._desiredSections.where(_baseSections.contains),
    ..._nonblankLines(_customSectionsController.text),
  ];

  Map<String, Object?> _buildContext() {
    final title = _controllers['title']!.text.trim();
    final desc = _controllers['description']?.text.trim() ?? '';

    final rawDraft = _controllers['source_draft']!.text.trim();
    ExtractedProjectData? extractedDoc;
    if (_documentMode && rawDraft.isNotEmpty) {
      extractedDoc = const DocumentProjectExtractor().extract(
        fileName: 'source_draft.txt',
        rawText: rawDraft,
      );
    }

    final researchQuestion = _documentMode && _controllers['research_question']!.text.trim().isEmpty
        ? (desc.isNotEmpty
            ? desc
            : (extractedDoc?.researchQuestion.isNotEmpty == true
                ? extractedDoc!.researchQuestion
                : 'How can the research in "$title" be systematically formalized and evaluated?'))
        : _controllers['research_question']!.text.trim();

    final researchField = _documentMode && _controllers['research_field']!.text.trim().isEmpty
        ? (extractedDoc?.researchField.isNotEmpty == true
            ? extractedDoc!.researchField
            : 'Scientific & Academic Research')
        : _controllers['research_field']!.text.trim();

    final objectives = _documentMode && _nonblankLines(_controllers['objectives']!.text).isEmpty
        ? (extractedDoc != null && extractedDoc.objectives.isNotEmpty
            ? extractedDoc.objectives
            : [
                if (desc.isNotEmpty) desc,
                'Formalize research methodology and experimental benchmark evaluation.',
              ])
        : _nonblankLines(_controllers['objectives']!.text);

    final claimedContribution = _documentMode && _controllers['claimed_contribution']!.text.trim().isEmpty
        ? (desc.isNotEmpty ? desc : (extractedDoc?.claimedContribution ?? ''))
        : _controllers['claimed_contribution']!.text.trim();

    final statusEntries = <String, Object?>{};
    for (final entry in _statusDetails.entries) {
      var currentStatus = _statuses[entry.key];
      var textVal = _controllers[entry.value]!.text.trim();
      if (_documentMode && textVal.isEmpty && extractedDoc != null) {
        final fallbackVal = switch (entry.value) {
          'methodology' => extractedDoc.methodology,
          'dataset_or_materials' => extractedDoc.dataset,
          'results' => extractedDoc.results,
          'limitations' => extractedDoc.limitations,
          _ => null,
        };
        if (fallbackVal != null && fallbackVal.trim().isNotEmpty) {
          textVal = fallbackVal.trim();
          currentStatus = 'provided';
        }
      }
      final statusVal = (_documentMode && (currentStatus == null || currentStatus == 'unknown'))
          ? (textVal.isNotEmpty ? 'provided' : 'not_available')
          : currentStatus;
      statusEntries[entry.key] = statusVal;
      statusEntries[entry.value] = textVal.isEmpty ? null : textVal;
    }

    final refLines = _nonblankLines(_controllers['references']!.text).isNotEmpty
        ? _nonblankLines(_controllers['references']!.text)
        : (extractedDoc?.references ?? const <String>[]);

    return {
      'title': title,
      'description': desc,
      'creation_mode': _documentMode ? 'document' : 'manual',
      'research_field': researchField,
      'research_question': researchQuestion,
      'objectives': objectives,
      'claimed_contribution': claimedContribution,
      ...statusEntries,
      'references': [
        for (var index = 0; index < refLines.length; index++)
          {
            'id': 'ref_${index + 1}',
            'text': refLines[index],
          },
      ],
      'preferences': {
        'target_word_count': _targetWordCount,
        'desired_sections': _requestedSections,
        'citation_style': _citationStyle,
        'page_layout': _pageLayout,
        'document_template': _documentTemplate,
        'include_review_notes_appendix': _includeReviewNotesAppendix,
        if (_documentTemplate == 'ieeetran_research_article')
          'include_index_terms': _includeIndexTerms,
        if (_documentTemplate == 'ieeetran_research_article' && _preprintOverlayEnabled)
          'preprint_overlay': {
            'enabled': true,
            if (_arxivIdController.text.trim().isNotEmpty)
              'arxiv_id': _arxivIdController.text.trim(),
            if (_arxivVersionController.text.trim().isNotEmpty)
              'version': _arxivVersionController.text.trim(),
            if (_arxivSubjectController.text.trim().isNotEmpty)
              'subject_classification': _arxivSubjectController.text.trim(),
            if (_arxivDateController.text.trim().isNotEmpty)
              'submission_date': _arxivDateController.text.trim(),
          },
        if (_authors.isNotEmpty)
          'authors': _authors.map((a) => a.toJson()).toList(),
        if (_affiliations.isNotEmpty)
          'affiliations': _affiliations.map((a) => a.toJson()).toList(),
        if (_attachedFigures.isNotEmpty)
          'figures': _attachedFigures.map((fig) {
            final pf = ProjectFigure.fromMap(fig, projectId: widget.project.id);
            return pf.toStructuredFigureMap();
          }).toList(),
      },
      if (_authors.isNotEmpty)
        'authors': _authors.map((a) => a.toJson()).toList(),
      if (_affiliations.isNotEmpty)
        'affiliations': _affiliations.map((a) => a.toJson()).toList(),
      'figures': _attachedFigures.isEmpty
          ? const <Map<String, Object?>>[]
          : _attachedFigures.map((fig) {
              final pf = ProjectFigure.fromMap(fig, projectId: _currentProject.id);
              return pf.toMetadataMap();
            }).toList(),
    };
  }

  List<String> _nonblankLines(String value) => value
      .split('\n')
      .map((line) => line.trim())
      .where((line) => line.isNotEmpty)
      .toList();

  String? _validateContext() {
    _fieldErrors.clear();
    _sectionError = null;

    if (_documentMode) {
      if (_controllers['source_draft']!.text.trim().isEmpty && _attachedFigures.isEmpty) {
        _fieldErrors['source_draft'] = 'Please upload a .txt, .md, .docx, .pdf, or image file.';
      }
      if (_controllers['source_draft']!.text.trim().isEmpty && _attachedFigures.isNotEmpty) {
        final buf = StringBuffer();
        for (final fig in _attachedFigures) {
          if (buf.isNotEmpty) buf.write('\n\n');
          buf.writeln('=== RESEARCH FIGURE: ${fig['name']} ===');
          buf.writeln('Caption: ${fig['caption']}');
          buf.writeln('Marker: ![${fig['caption']}](${fig['id']})');
          buf.writeln('Visual Research Material: Attached empirical figure and experimental evidence representing ${fig['caption']}.');
        }
        _controllers['source_draft']!.text = buf.toString();
      }
      if (_controllers['title']!.text.trim().isEmpty &&
          (_controllers['source_draft']!.text.trim().isNotEmpty || _attachedFigures.isNotEmpty)) {
        _controllers['title']!.text = _analysisResponse?.inferredTitle.isNotEmpty == true
            ? _analysisResponse!.inferredTitle
            : (_attachedFigures.isNotEmpty
                ? _attachedFigures.first['caption'].toString().replaceFirst(RegExp(r'^Figure \d+:\s*'), '')
                : 'Scientific Research Study');
      }
      if ((_controllers['description']?.text.trim() ?? '').isEmpty &&
          (_controllers['source_draft']!.text.trim().isNotEmpty || _attachedFigures.isNotEmpty)) {
        _controllers['description']!.text =
            'Investigation and manuscript synthesis based on the supplied research dossier.';
      }
      _formKey.currentState?.validate();
      if (_fieldErrors.isNotEmpty) {
        return 'Complete the highlighted fields.';
      }
      return null;
    }

    const requiredInputs = <String, String>{
      'title': 'Working title',
      'research_field': 'Research field',
      'research_question': 'Research question',
      'objectives': 'Objectives',
      'source_draft': 'Existing draft',
    };
    for (final entry in requiredInputs.entries) {
      if (_controllers[entry.key]!.text.trim().isEmpty) {
        _fieldErrors[entry.key] = '${entry.value} is required.';
      }
    }
    for (final entry in _statusDetails.entries) {
      if (_statuses[entry.key] == 'provided' &&
          _controllers[entry.value]!.text.trim().isEmpty) {
        _fieldErrors[entry.value] =
            '${_label(entry.value)} details are required when status is provided.';
      }
    }
    _formKey.currentState!.validate();
    if (_fieldErrors.isNotEmpty) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (_scrollController.hasClients) {
          _scrollController.animateTo(
            0,
            duration: const Duration(milliseconds: 250),
            curve: Curves.easeOut,
          );
        }
      });
      return 'Complete the highlighted fields.';
    }
    final refs = _nonblankLines(_controllers['references']!.text);
    if (refs.length > 50 || refs.any((text) => text.length > 2000)) {
      _fieldErrors['references'] =
          'Use at most 50 references, each up to 2,000 characters.';
      return 'References must have at most 50 entries, each up to 2,000 characters.';
    }
    final objectives = _nonblankLines(_controllers['objectives']!.text);
    if (objectives.isEmpty ||
        objectives.length > 20 ||
        objectives.any((text) => text.length > 1000)) {
      _fieldErrors['objectives'] =
          'Use 1–20 objectives, each up to 1,000 characters.';
      return 'Add 1–20 objectives, each up to 1,000 characters.';
    }
    final sections = _requestedSections;
    if (sections.length > 15 || sections.toSet().length != sections.length) {
      _sectionError = 'Choose up to 15 unique sections.';
      return 'Choose up to 15 unique sections.';
    }
    if (sections.any(
      (section) => !RegExp(r'^[a-z][a-z0-9_]{1,39}$').hasMatch(section),
    )) {
      _sectionError =
          'IDs must start with a lowercase letter and contain only lowercase letters, numbers, or underscores.';
      return 'Section IDs must start with a lowercase letter and use lowercase letters, numbers, or underscores.';
    }
    return null;
  }

  List<Widget> _buildDocumentModeWidgets() {
    final hasContent = _controllers['source_draft']!.text.trim().isNotEmpty || _attachedFigures.isNotEmpty;
    final charCount = _controllers['source_draft']!.text.length;

    return [
      // 1. Primary Upload-First Hero Card
      Card(
        elevation: 0,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(12),
          side: BorderSide(
            color: hasContent ? Colors.green.shade300 : Theme.of(context).colorScheme.outlineVariant,
            width: hasContent ? 1.5 : 1.0,
          ),
        ),
        color: hasContent ? Colors.green.shade50.withValues(alpha: 0.3) : Theme.of(context).colorScheme.surface,
        child: Padding(
          padding: const EdgeInsets.all(20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Container(
                    padding: const EdgeInsets.all(10),
                    decoration: BoxDecoration(
                      color: hasContent ? Colors.green.shade100 : Colors.indigo.shade50,
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: Icon(
                      hasContent ? Icons.check_circle_outline : Icons.upload_file_outlined,
                      color: hasContent ? Colors.green.shade800 : Colors.indigo.shade700,
                      size: 28,
                    ),
                  ),
                  const SizedBox(width: 14),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Wrap(
                          crossAxisAlignment: WrapCrossAlignment.center,
                          spacing: 8,
                          runSpacing: 4,
                          children: [
                            Text(
                              'Upload Research Material',
                              style: Theme.of(context).textTheme.titleLarge?.copyWith(
                                fontWeight: FontWeight.bold,
                              ),
                            ),
                            Container(
                              padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                              decoration: BoxDecoration(
                                color: Colors.indigo.shade50,
                                borderRadius: BorderRadius.circular(4),
                              ),
                              child: const Text(
                                'Generate from File (.txt/.md)',
                                style: TextStyle(fontSize: 10, fontWeight: FontWeight.bold, color: Colors.indigo),
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 4),
                        Text(
                          'Upload notes, experimental results, manuscripts, drafts, or research images. The AI will extract content, analyze research quality, and synthesize the paper.',
                          style: TextStyle(
                            color: Theme.of(context).colorScheme.onSurfaceVariant,
                            fontSize: 13,
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 16),
              // Supported format chips
              Wrap(
                spacing: 8,
                runSpacing: 6,
                children: [
                  for (final ext in ['.txt', '.md', '.docx', '.pdf', '.png', '.jpg'])
                    Container(
                      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                      decoration: BoxDecoration(
                        color: Colors.grey.shade100,
                        borderRadius: BorderRadius.circular(6),
                        border: Border.all(color: Colors.grey.shade300),
                      ),
                      child: Text(
                        ext,
                        style: const TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w600,
                          fontFamily: 'monospace',
                        ),
                      ),
                    ),
                ],
              ),
              const SizedBox(height: 16),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  FilledButton.tonalIcon(
                    key: const ValueKey('button-choose-doc-file'),
                    onPressed: _importing ? null : () => _importFiles(),
                    icon: _importing
                        ? const SizedBox(
                            width: 14,
                            height: 14,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.folder_open),
                    label: Text(
                      _importing
                          ? 'Extracting…'
                          : (hasContent ? 'Change file' : 'Choose file'),
                    ),
                  ),
                  if (hasContent) ...[
                    OutlinedButton.icon(
                      onPressed: () {
                        setState(() {
                          _controllers['source_draft']!.clear();
                          _attachedFiles.clear();
                          _attachedFigures.clear();
                          _analysisResponse = null;
                          _showAdditionalInfoInterface = false;
                        });
                      },
                      icon: const Icon(Icons.clear, size: 16),
                      label: const Text('Clear'),
                    ),
                  ],
                ],
              ),
              if (_importMessage != null) ...[
                const SizedBox(height: 12),
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                  decoration: BoxDecoration(
                    color: _importError ? Colors.red.shade50 : Colors.green.shade50,
                    borderRadius: BorderRadius.circular(6),
                    border: Border.all(
                      color: _importError ? Colors.red.shade300 : Colors.green.shade300,
                    ),
                  ),
                  child: Row(
                    children: [
                      Icon(
                        _importError ? Icons.error_outline : Icons.check_circle_outline,
                        size: 16,
                        color: _importError ? Colors.red.shade900 : Colors.green.shade900,
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          _importMessage!,
                          style: TextStyle(
                            fontSize: 12,
                            color: _importError ? Colors.red.shade900 : Colors.green.shade900,
                            fontWeight: FontWeight.w500,
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ],
              if (_fieldErrors.containsKey('source_draft')) ...[
                const SizedBox(height: 8),
                Text(
                  _fieldErrors['source_draft']!,
                  style: TextStyle(
                    color: Theme.of(context).colorScheme.error,
                    fontSize: 12,
                  ),
                ),
              ],
              if (hasContent) ...[
                const SizedBox(height: 12),
                Card(
                  elevation: 0,
                  color: Theme.of(context).colorScheme.surfaceContainerHighest.withValues(alpha: 0.4),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(8),
                    side: BorderSide(color: Theme.of(context).colorScheme.outlineVariant),
                  ),
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: LayoutBuilder(
                      builder: (context, constraints) {
                        final isNarrow = constraints.maxWidth < 320;
                        if (isNarrow) {
                          return Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Row(
                                children: [
                                  Icon(
                                    Icons.article_outlined,
                                    color: Theme.of(context).colorScheme.primary,
                                    size: 20,
                                  ),
                                  const SizedBox(width: 8),
                                  Expanded(
                                    child: Text(
                                      _attachedFiles.isNotEmpty
                                          ? _attachedFiles.first.name
                                          : 'Attached Research Material',
                                      style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13),
                                      maxLines: 1,
                                      overflow: TextOverflow.ellipsis,
                                    ),
                                  ),
                                ],
                              ),
                              const SizedBox(height: 6),
                              Text(
                                '$charCount characters • ~${(charCount / 6).round()} words ready for synthesis',
                                style: Theme.of(context).textTheme.bodySmall?.copyWith(fontSize: 11),
                                maxLines: 2,
                                overflow: TextOverflow.ellipsis,
                              ),
                              const SizedBox(height: 6),
                              Container(
                                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                                decoration: BoxDecoration(
                                  color: Colors.green.shade50,
                                  borderRadius: BorderRadius.circular(12),
                                  border: Border.all(color: Colors.green.shade300),
                                ),
                                child: Text(
                                  'Ready for AI analysis',
                                  style: TextStyle(
                                    color: Colors.green.shade900,
                                    fontSize: 11,
                                    fontWeight: FontWeight.w500,
                                  ),
                                ),
                              ),
                            ],
                          );
                        }

                        return Row(
                          children: [
                            Icon(
                              Icons.article_outlined,
                              color: Theme.of(context).colorScheme.primary,
                              size: 24,
                            ),
                            const SizedBox(width: 10),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    _attachedFiles.isNotEmpty
                                        ? _attachedFiles.first.name
                                        : 'Attached Research Material',
                                    style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13),
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                  ),
                                  const SizedBox(height: 2),
                                  Text(
                                    '$charCount characters • ~${(charCount / 6).round()} words ready for synthesis',
                                    style: Theme.of(context).textTheme.bodySmall?.copyWith(fontSize: 11),
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                  ),
                                ],
                              ),
                            ),
                            const SizedBox(width: 8),
                            Container(
                              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                              decoration: BoxDecoration(
                                color: Colors.green.shade50,
                                borderRadius: BorderRadius.circular(12),
                                border: Border.all(color: Colors.green.shade300),
                              ),
                              child: Text(
                                'Ready for AI analysis',
                                style: TextStyle(
                                  color: Colors.green.shade900,
                                  fontSize: 11,
                                  fontWeight: FontWeight.w500,
                                ),
                              ),
                            ),
                          ],
                        );
                      },
                    ),
                  ),
                ),
                const SizedBox(height: 8),
              ],
              const SizedBox(height: 12),
              _textField(
                'source_draft',
                'Source research material / draft',
                maxLength: 50000,
                minLines: 3,
                maxLines: 6,
                helper: hasContent
                    ? 'Document attached ($charCount characters)'
                    : 'Upload a file above or paste research notes directly.',
              ),
            ],
          ),
        ),
      ),
      const SizedBox(height: 16),
      // 2. Paper brief details
      Text(
        'Project brief',
        style: Theme.of(context).textTheme.titleLarge,
      ),
      const SizedBox(height: 16),
      _textField(
        'title',
        'Working title',
        maxLength: 300,
        requiredField: false,
      ),
      _textField(
        'description',
        'Paper description',
        maxLength: 4000,
        minLines: 3,
        requiredField: false,
        helper: '(Optional) What is this paper about? Summarize the scope, problem, and focus.',
        hintText: 'e.g. This research develops equivariant neural graph decoders for surface code quantum error correction...',
      ),
      const SizedBox(height: 16),
      // 2. Research parameters: conditional AI clarification & specific parameters
      if (_analysisResponse != null || _showAdditionalInfoInterface) ...[
        _buildAdditionalInformationCard(),
        const SizedBox(height: 16),
      ],
      // Advanced: Specific Research Parameters (Optional Expandable)
      Card(
        child: ExpansionTile(
          key: const ValueKey('expansion-specific-parameters'),
          leading: const Icon(Icons.tune),
          title: const Text('Specific Research Parameters (Optional)'),
          subtitle: const Text('Declare status and explicit methodology, dataset, and results details.'),
          children: [
            Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                children: [
                  for (final key in _statusChoices.keys) _statusGroup(key),
                  _textField('methodology', 'Methodology notes', maxLength: 20000, minLines: 2),
                  _textField('dataset_or_materials', 'Dataset / Materials notes', maxLength: 20000, minLines: 2),
                  _textField('results', 'Results notes', maxLength: 20000, minLines: 2),
                  _textField('limitations', 'Limitations notes', maxLength: 20000, minLines: 2),
                ],
              ),
            ),
          ],
        ),
      ),
      const SizedBox(height: 16),
      // 3. Paper format and citation settings
      _buildManuscriptDepthSelector(),
      const SizedBox(height: 16),
      // 4. Authors and affiliations
      _buildAuthorsAndAffiliationsSection(),
      const SizedBox(height: 16),
      // 5. Figures and visual assets
      _buildFiguresSection(),
      const SizedBox(height: 16),
      // 6. Review preferences
      OutlinedButton.icon(
        key: const ValueKey('button-review-before-generation-docmode'),
        onPressed: _showSummary,
        icon: const Icon(Icons.fact_check_outlined),
        label: const Text('Review before generation'),
      ),
      const SizedBox(height: 16),
      // 7. Generation and saved-paper status
      _buildDocumentModeExportAndVersionsSection(),
      const SizedBox(height: 32),
    ];
  }

  Future<void> _openManuscriptVersions() async {
    await Navigator.of(context).push<void>(
      MaterialPageRoute(
        builder: (_) => ManuscriptVersionsPage(
          project: _currentProject,
          repository: widget.repository,
          generationApi: widget.generationApi,
          exportApi: widget.exportApi,
          fileSaver: widget.fileSaver,
          onOpenVersion: (version, mode) => _viewVersion(version, mode: mode),
          onVersionRestored: (restored) {
            setState(() {
              _persistedVersionForResult = restored;
              _versions = widget.repository.listPaperVersions(_currentProject.id);
            });
          },
        ),
      ),
    );
    final refreshed = await widget.repository.getProject(_currentProject.id);
    if (mounted) {
      setState(() {
        if (refreshed != null) _currentProject = refreshed;
        _versions = widget.repository.listPaperVersions(_currentProject.id);
      });
    }
  }

  Future<void> _viewVersion(
    PaperVersion version, {
    PaperWorkspaceMode mode = PaperWorkspaceMode.editor,
  }) async {
    final latestProject =
        await widget.repository.getProject(widget.project.id) ?? widget.project;
    if (!mounted) return;
    await Navigator.of(context).push<void>(
      MaterialPageRoute<void>(
        builder: (_) => PaperEditorPage(
          repository: widget.repository,
          generationApi: widget.generationApi,
          project: latestProject,
          initialVersion: version,
          initialMode: mode,
          exportApi: widget.exportApi,
          fileSaver: widget.fileSaver,
        ),
      ),
    );
    if (mounted) {
      final refreshed = await widget.repository.getProject(_currentProject.id);
      if (!mounted) return;
      setState(() {
        if (refreshed != null) _currentProject = refreshed;
        _versions = widget.repository.listPaperVersions(_currentProject.id);
      });
    }
  }

  Future<void> _downloadVersionDocx(PaperVersion version) async {
    if (_isExporting) return;
    PaperDraftPayload paperToExport;
    try {
      paperToExport = PaperDraftPayload.fromJson(version.paper);
    } catch (e) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Cannot parse version data: $e')),
      );
      return;
    }

    if (paperToExport.title.trim().isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Cannot export: Paper title cannot be blank.')),
      );
      return;
    }
    if (paperToExport.sections.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Cannot export: Paper must contain at least one section.')),
      );
      return;
    }

    setState(() => _isExporting = true);
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text('Exporting Version ${version.versionNumber} to DOCX…'),
        duration: const Duration(seconds: 2),
      ),
    );

    try {
      final resolvedPaper = await resolveFiguresForExport(
        paper: paperToExport,
        repository: widget.repository,
        projectId: widget.project.id,
      );
      final result = await _exportApi.exportDocx(
        resolvedPaper,
        includeReviewNotesAppendix: _includeReviewNotesAppendix,
      );
      final savedPath = await _fileSaver.saveDocx(
        bytes: result.bytes,
        suggestedFilename: result.suggestedFilename,
      );
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('Exported DOCX: $savedPath'),
          backgroundColor: Colors.green.shade800,
        ),
      );
    } on DocxExportFailure catch (failure) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('Export failed: ${failure.userMessage}'),
          backgroundColor: Theme.of(context).colorScheme.error,
        ),
      );
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('Export error: $e'),
          backgroundColor: Theme.of(context).colorScheme.error,
        ),
      );
    } finally {
      if (mounted) setState(() => _isExporting = false);
    }
  }

  Future<void> _downloadVersionPdf(PaperVersion version) async {
    if (_isExporting) return;
    PaperDraftPayload paperToExport;
    try {
      paperToExport = PaperDraftPayload.fromJson(version.paper);
    } catch (e) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Cannot parse version data: $e')),
      );
      return;
    }

    if (paperToExport.title.trim().isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Cannot export: Paper title cannot be blank.')),
      );
      return;
    }
    if (paperToExport.sections.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Cannot export: Paper must contain at least one section.')),
      );
      return;
    }

    setState(() => _isExporting = true);
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text('Exporting Version ${version.versionNumber} to PDF…'),
        duration: const Duration(seconds: 2),
      ),
    );

    try {
      final resolvedPaper = await resolveFiguresForExport(
        paper: paperToExport,
        repository: widget.repository,
        projectId: widget.project.id,
      );
      final result = await _exportApi.exportPdf(
        resolvedPaper,
        includeReviewNotesAppendix: _includeReviewNotesAppendix,
      );
      final savedPath = await _fileSaver.savePdf(
        bytes: result.bytes,
        suggestedFilename: result.suggestedFilename,
      );
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('Exported PDF: $savedPath'),
          backgroundColor: Colors.green.shade800,
        ),
      );
    } on DocxExportFailure catch (failure) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('Export failed: ${failure.userMessage}'),
          backgroundColor: Theme.of(context).colorScheme.error,
        ),
      );
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('Export error: $e'),
          backgroundColor: Theme.of(context).colorScheme.error,
        ),
      );
    } finally {
      if (mounted) setState(() => _isExporting = false);
    }
  }

  String _formatDate(DateTime date) {
    final local = date.toLocal();
    return '${local.year}-${local.month.toString().padLeft(2, '0')}-${local.day.toString().padLeft(2, '0')}';
  }

  Widget _buildDocumentModeExportAndVersionsSection() {
    return FutureBuilder<List<PaperVersion>>(
      future: _versions,
      builder: (context, snapshot) {
        if (snapshot.connectionState == ConnectionState.waiting &&
            _currentProject.currentPaperVersionId != null) {
          return Card(
            key: const ValueKey('card-document-mode-export-versions'),
            elevation: 2,
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(12),
              side: BorderSide(color: Colors.teal.shade300),
            ),
            child: const Padding(
              padding: EdgeInsets.all(24),
              child: Center(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    CircularProgressIndicator(),
                    SizedBox(height: 12),
                    Text('Loading saved manuscript...'),
                  ],
                ),
              ),
            ),
          );
        }

        final versions = snapshot.data ?? [];
        final hasVersions = versions.isNotEmpty;

        return Card(
          key: const ValueKey('card-document-mode-export-versions'),
          elevation: 2,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
            side: BorderSide(
              color: hasVersions ? Colors.teal.shade400 : Colors.grey.shade300,
              width: hasVersions ? 1.5 : 1,
            ),
          ),
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Icon(
                      hasVersions ? Icons.description : Icons.article_outlined,
                      color: hasVersions ? Colors.teal.shade700 : Colors.grey.shade600,
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        hasVersions ? 'Generated Paper & Export' : 'Generated Paper',
                        style: Theme.of(context).textTheme.titleMedium?.copyWith(
                          fontWeight: FontWeight.bold,
                        ),
                      ),
                    ),
                    if (hasVersions)
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                        decoration: BoxDecoration(
                          color: Colors.teal.shade50,
                          borderRadius: BorderRadius.circular(12),
                          border: Border.all(color: Colors.teal.shade200),
                        ),
                        child: Text(
                          '${versions.length} version${versions.length == 1 ? '' : 's'}',
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w600,
                            color: Colors.teal.shade800,
                          ),
                        ),
                      ),
                  ],
                ),
                const SizedBox(height: 12),
                if (!hasVersions) ...[
                  Text(
                    'No paper generated yet. Tap "Generate" below to analyze your attached research material and synthesize your paper draft.',
                    style: TextStyle(color: Colors.grey.shade600, fontSize: 13),
                  ),
                  const SizedBox(height: 8),
                  Text(
                    'Once generated, your paper will appear here with direct options to View & Edit in the full editor or Download as DOCX or PDF.',
                    style: TextStyle(
                      color: Colors.grey.shade600,
                      fontSize: 12,
                      fontStyle: FontStyle.italic,
                    ),
                  ),
                ] else ...[
                  Builder(
                    builder: (context) {
                      final latest = (_currentProject.currentPaperVersionId != null
                              ? versions
                                  .where((v) => v.id == _currentProject.currentPaperVersionId)
                                  .firstOrNull
                              : null) ??
                          versions.last;
                      final paperData = latest.paper;
                      final title = paperData['title'] as String? ?? 'Research Paper';
                      final sections = paperData['sections'] as List? ?? [];
                      final figures = paperData['figures'] as List? ?? [];
                      final authors = paperData['authors'] as List? ?? [];
                      final formatLabel = SavedManuscript.formatTemplateLabel(latest.paperFormat);
                      final citationLabel = SavedManuscript.formatCitationStyleLabel(
                        latest.citationStyle,
                      );
                      return Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Container(
                            key: const ValueKey('generated-paper-summary-card'),
                            padding: const EdgeInsets.all(14),
                            decoration: BoxDecoration(
                              color: Colors.teal.shade50,
                              borderRadius: BorderRadius.circular(10),
                              border: Border.all(color: Colors.teal.shade200),
                            ),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Row(
                                  children: [
                                    Chip(
                                      label: Text(
                                        'Active: v${latest.versionNumber}',
                                        style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 12),
                                      ),
                                      backgroundColor: Colors.teal.shade100,
                                      visualDensity: VisualDensity.compact,
                                      padding: EdgeInsets.zero,
                                    ),
                                    const SizedBox(width: 8),
                                    Expanded(
                                      child: Text(
                                        title,
                                        style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 14),
                                        maxLines: 2,
                                        overflow: TextOverflow.ellipsis,
                                      ),
                                    ),
                                    const SizedBox(width: 6),
                                    Container(
                                      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                                      decoration: BoxDecoration(
                                        color: Colors.green.shade100,
                                        borderRadius: BorderRadius.circular(4),
                                      ),
                                      child: Text(
                                        'Saved',
                                        style: TextStyle(
                                          fontSize: 10,
                                          fontWeight: FontWeight.bold,
                                          color: Colors.green.shade900,
                                        ),
                                      ),
                                    ),
                                  ],
                                ),
                                const SizedBox(height: 6),
                                Text(
                                  '$formatLabel · $citationLabel citations · Last generated ${_formatDate(latest.createdAt)}',
                                  style: TextStyle(fontSize: 12, color: Colors.grey.shade800),
                                ),
                                const SizedBox(height: 2),
                                Text(
                                  '${sections.length} sections · ${figures.length} figures'
                                  '${authors.isNotEmpty ? ' · ${authors.length} authors' : ''}'
                                  ' · ${latest.generationType.label}',
                                  style: TextStyle(fontSize: 12, color: Colors.grey.shade700),
                                ),
                                const SizedBox(height: 12),
                                Wrap(
                                  spacing: 10,
                                  runSpacing: 8,
                                  children: [
                                    FilledButton.icon(
                                      key: const ValueKey('button-view-latest-paper'),
                                      onPressed: () => _viewVersion(latest),
                                      icon: const Icon(Icons.visibility_outlined, size: 18),
                                      label: const Text('View Paper'),
                                      style: FilledButton.styleFrom(
                                        backgroundColor: Colors.teal.shade700,
                                      ),
                                    ),
                                    FilledButton.icon(
                                      key: const ValueKey('button-edit-latest-paper'),
                                      onPressed: () => _viewVersion(latest, mode: PaperWorkspaceMode.editor),
                                      icon: const Icon(Icons.edit_note, size: 18),
                                      label: const Text('Edit Paper'),
                                      style: FilledButton.styleFrom(
                                        backgroundColor: Colors.indigo.shade700,
                                      ),
                                    ),
                                    FilledButton.tonalIcon(
                                      key: const ValueKey('button-download-latest-docx'),
                                      onPressed: _isExporting ? null : () => _downloadVersionDocx(latest),
                                      icon: _isExporting
                                          ? const SizedBox(
                                              width: 14,
                                              height: 14,
                                              child: CircularProgressIndicator(strokeWidth: 2),
                                            )
                                          : const Icon(Icons.download, size: 18),
                                      label: const Text('Download DOCX'),
                                    ),
                                    FilledButton.tonalIcon(
                                      key: const ValueKey('button-download-latest-pdf'),
                                      onPressed: _isExporting ? null : () => _downloadVersionPdf(latest),
                                      icon: const Icon(Icons.picture_as_pdf_outlined, size: 18),
                                      label: const Text('Download PDF'),
                                    ),
                                    OutlinedButton.icon(
                                      key: const ValueKey('button-view-version-history'),
                                      onPressed: _openManuscriptVersions,
                                      icon: const Icon(Icons.history, size: 18),
                                      label: Text('View Versions (${versions.length})'),
                                    ),
                                  ],
                                ),
                              ],
                            ),
                          ),
                          const SizedBox(height: 12),
                          const Divider(),
                          const SizedBox(height: 4),
                          Row(
                            mainAxisAlignment: MainAxisAlignment.spaceBetween,
                            children: [
                              Text(
                                'All Saved Versions',
                                style: TextStyle(
                                  fontSize: 13,
                                  fontWeight: FontWeight.bold,
                                  color: Colors.grey.shade800,
                                ),
                              ),
                              TextButton.icon(
                                onPressed: _openManuscriptVersions,
                                icon: const Icon(Icons.open_in_new, size: 16),
                                label: const Text('Manuscript Versions'),
                              ),
                            ],
                          ),
                          const SizedBox(height: 6),
                          for (final v in versions)
                            ListTile(
                              key: ValueKey('version-${v.versionNumber}'),
                              dense: true,
                              contentPadding: EdgeInsets.zero,
                              title: Text(
                                'Version ${v.versionNumber}',
                                style: TextStyle(
                                  fontWeight: v.id == latest.id ? FontWeight.bold : FontWeight.normal,
                                ),
                              ),
                              subtitle: Text('${v.origin.name} · ${_formatDate(v.createdAt)}'),
                              trailing: Row(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  IconButton(
                                    key: ValueKey('button-view-version-${v.versionNumber}'),
                                    tooltip: 'View / Edit in paper editor',
                                    icon: const Icon(Icons.visibility_outlined, size: 20),
                                    onPressed: () => _viewVersion(v),
                                  ),
                                  IconButton(
                                    key: ValueKey('button-view-version-pdf-${v.versionNumber}'),
                                    tooltip: 'View as PDF',
                                    icon: const Icon(Icons.picture_as_pdf, size: 20),
                                    onPressed: () => _viewVersion(v, mode: PaperWorkspaceMode.pdf),
                                  ),
                                  IconButton(
                                    key: ValueKey('button-download-version-${v.versionNumber}'),
                                    tooltip: 'Download DOCX',
                                    icon: const Icon(Icons.file_download_outlined, size: 20),
                                    onPressed: _isExporting ? null : () => _downloadVersionDocx(v),
                                  ),
                                  IconButton(
                                    key: ValueKey('button-download-version-pdf-${v.versionNumber}'),
                                    tooltip: 'Download PDF',
                                    icon: const Icon(Icons.picture_as_pdf_outlined, size: 20),
                                    onPressed: _isExporting ? null : () => _downloadVersionPdf(v),
                                  ),
                                  if (v.id != latest.id)
                                    IconButton(
                                      key: ValueKey('button-restore-version-${v.versionNumber}'),
                                      tooltip: 'Restore this version as current',
                                      icon: const Icon(Icons.restore, size: 20),
                                      onPressed: () async {
                                        final confirmed = await showDialog<bool>(
                                          context: context,
                                          builder: (ctx) => AlertDialog(
                                            title: Text('Restore Version ${v.versionNumber}?'),
                                            content: const Text(
                                              'This will save a new version snapshot containing the contents of this past version.',
                                            ),
                                            actions: [
                                              TextButton(
                                                onPressed: () => Navigator.pop(ctx, false),
                                                child: const Text('Cancel'),
                                              ),
                                              FilledButton(
                                                onPressed: () => Navigator.pop(ctx, true),
                                                child: const Text('Restore'),
                                              ),
                                            ],
                                          ),
                                        );
                                        if (confirmed == true && mounted) {
                                          final restored = await widget.repository.restorePaperVersion(
                                            projectId: _currentProject.id,
                                            targetVersionId: v.id,
                                          );
                                          final refreshed = await widget.repository.getProject(_currentProject.id);
                                          if (mounted) {
                                            setState(() {
                                              if (refreshed != null) {
                                                _currentProject = refreshed;
                                              }
                                              _persistedVersionForResult = restored;
                                              _versions = widget.repository.listPaperVersions(_currentProject.id);
                                            });
                                            _showMessage('Restored version ${v.versionNumber} as Version ${restored.versionNumber}.');
                                          }
                                        }
                                      },
                                    ),
                                ],
                              ),
                              onTap: () => _viewVersion(v),
                            ),
                        ],
                      );
                    },
                  ),
                ],
              ],
            ),
          ),
        );
      },
    );
  }

  Widget _buildAdditionalInformationCard() {
    final analysis = _analysisResponse;
    if (analysis == null) return const SizedBox.shrink();

    return Card(
      elevation: 2,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(
          color: analysis.requiresClarification ? Colors.amber.shade600 : Colors.blue.shade300,
          width: 1.5,
        ),
      ),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(
                  analysis.requiresClarification ? Icons.announcement_outlined : Icons.insights_outlined,
                  color: analysis.requiresClarification ? Colors.amber.shade900 : Colors.blue.shade900,
                  size: 24,
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    analysis.requiresClarification
                        ? 'AI Clarification & Quality Review Required'
                        : 'AI Research Analysis & Outline',
                    style: Theme.of(context).textTheme.titleMedium?.copyWith(
                      fontWeight: FontWeight.bold,
                      color: analysis.requiresClarification ? Colors.amber.shade900 : Colors.blue.shade900,
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            if (analysis.inferredTitle.isNotEmpty) ...[
              Text(
                'Inferred Topic: ${analysis.inferredTitle}',
                style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 13),
              ),
              const SizedBox(height: 4),
            ],
            if (analysis.inferredField.isNotEmpty) ...[
              Text(
                'Academic Field: ${analysis.inferredField}',
                style: TextStyle(fontSize: 12, color: Colors.grey.shade800),
              ),
              const SizedBox(height: 12),
            ],
            if (analysis.suggestedOutline.isNotEmpty) ...[
              const Text(
                'AI-Proposed Dynamic Section Outline:',
                style: TextStyle(fontWeight: FontWeight.bold, fontSize: 13),
              ),
              const SizedBox(height: 6),
              Container(
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: Colors.grey.shade50,
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(color: Colors.grey.shade200),
                ),
                child: Column(
                  children: [
                    for (final sec in analysis.suggestedOutline)
                      Padding(
                        padding: const EdgeInsets.symmetric(vertical: 3),
                        child: Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            const Icon(Icons.arrow_right, size: 18, color: Colors.indigo),
                            const SizedBox(width: 4),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    sec.heading,
                                    style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 12),
                                  ),
                                  if (sec.rationale.isNotEmpty)
                                    Text(
                                      sec.rationale,
                                      style: TextStyle(fontSize: 11, color: Colors.grey.shade700),
                                    ),
                                ],
                              ),
                            ),
                          ],
                        ),
                      ),
                  ],
                ),
              ),
              const SizedBox(height: 16),
            ],
            if (analysis.warnings.isNotEmpty) ...[
              Text(
                'Research Integrity & Consistency Warnings:',
                style: TextStyle(
                  fontWeight: FontWeight.bold,
                  fontSize: 13,
                  color: Colors.amber.shade900,
                ),
              ),
              const SizedBox(height: 6),
              for (final w in analysis.warnings)
                Container(
                  margin: const EdgeInsets.only(bottom: 8),
                  padding: const EdgeInsets.all(10),
                  decoration: BoxDecoration(
                    color: w.severity == 'critical' ? Colors.red.shade50 : Colors.amber.shade50,
                    borderRadius: BorderRadius.circular(6),
                    border: Border.all(
                      color: w.severity == 'critical' ? Colors.red.shade300 : Colors.amber.shade300,
                    ),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Icon(
                            w.severity == 'critical' ? Icons.error_outline : Icons.warning_amber,
                            size: 16,
                            color: w.severity == 'critical' ? Colors.red.shade900 : Colors.amber.shade900,
                          ),
                          const SizedBox(width: 6),
                          Expanded(
                            child: Text(
                              w.message,
                              style: TextStyle(
                                fontWeight: FontWeight.bold,
                                fontSize: 12,
                                color: w.severity == 'critical' ? Colors.red.shade900 : Colors.amber.shade900,
                              ),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 4),
                      Text(
                        'Why this matters: ${w.whyItMatters}',
                        style: const TextStyle(fontSize: 11),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        'Potential impact: ${w.potentialImpact}',
                        style: const TextStyle(fontSize: 11),
                      ),
                    ],
                  ),
                ),
              const SizedBox(height: 12),
            ],
            if (analysis.clarificationQuestions.isNotEmpty) ...[
              Text(
                'AI Clarification Requests:',
                style: TextStyle(
                  fontWeight: FontWeight.bold,
                  fontSize: 13,
                  color: Colors.blue.shade900,
                ),
              ),
              const SizedBox(height: 6),
              for (final q in analysis.clarificationQuestions)
                Builder(
                  builder: (context) {
                    _clarificationControllers.putIfAbsent(q.id, () => TextEditingController());
                    final controller = _clarificationControllers[q.id]!;
                    return Container(
                      margin: const EdgeInsets.only(bottom: 10),
                      padding: const EdgeInsets.all(10),
                      decoration: BoxDecoration(
                        color: Colors.white,
                        borderRadius: BorderRadius.circular(6),
                        border: Border.all(color: Colors.blue.shade200),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Container(
                                padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                                decoration: BoxDecoration(
                                  color: q.isEssential ? Colors.red.shade100 : Colors.grey.shade200,
                                  borderRadius: BorderRadius.circular(4),
                                ),
                                child: Text(
                                  q.isEssential ? 'REQUIRED' : 'OPTIONAL',
                                  style: TextStyle(
                                    fontSize: 10,
                                    fontWeight: FontWeight.bold,
                                    color: q.isEssential ? Colors.red.shade900 : Colors.grey.shade800,
                                  ),
                                ),
                              ),
                              const SizedBox(width: 8),
                              Expanded(
                                child: Text(
                                  q.question,
                                  style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 12),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 4),
                          Text(
                            'Reason: ${q.whyNeeded}',
                            style: TextStyle(fontSize: 11, color: Colors.grey.shade700),
                          ),
                          const SizedBox(height: 6),
                          TextField(
                            key: ValueKey('clarification-input-${q.id}'),
                            controller: controller,
                            maxLines: 2,
                            decoration: const InputDecoration(
                              hintText: 'Type clarification or empirical details here...',
                              border: OutlineInputBorder(),
                              isDense: true,
                              contentPadding: EdgeInsets.all(8),
                            ),
                          ),
                        ],
                      ),
                    );
                  },
                ),
            ],
            const SizedBox(height: 12),
            SizedBox(
              width: double.infinity,
              child: FilledButton.icon(
                key: const ValueKey('button-confirm-clarifications-generate'),
                onPressed: () {
                  setState(() => _clarificationsConfirmed = true);
                  _generate();
                },
                icon: const Icon(Icons.check),
                label: const Text('Confirm Clarifications & Generate Draft'),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Future<bool> _save({bool showMessage = true}) async {
    final error = _validateContext();
    if (error != null) {
      setState(() {});
      if (showMessage) _showMessage(error, isError: true);
      return false;
    }
    setState(() => _saving = true);
    try {
      final updated = await widget.repository.updateProjectInputs(
        projectId: _currentProject.id,
        title: _controllers['title']!.text,
        projectContext: _buildContext(),
        sourceDraft: _controllers['source_draft']!.text,
      );
      if (!mounted) return false;
      setState(() {
        _currentProject = updated;
        _saving = false;
        _initialFingerprint = _fingerprint();
      });
      if (showMessage) _showMessage('Project saved on this device.');
      return true;
    } on Object catch (e, st) {
      debugPrint('Failed to save project inputs: $e\n$st');
      if (!mounted) return false;
      setState(() => _saving = false);
      _showMessage(
        'The project could not be saved. Your last saved copy remains available.',
        isError: true,
      );
      return false;
    }
  }

  Future<void> _generate() async {
    if (_generationPhase == GenerationPhase.generating || _isAnalyzing) return;
    setState(() {
      _generationPhase = GenerationPhase.validating;
      _generationFailure = null;
      _analysisWarningMessage = null;
    });
    final validationError = _validateContext();
    if (validationError != null) {
      setState(() => _generationPhase = GenerationPhase.ready);
      setState(() {});
      _showMessage(validationError, isError: true);
      return;
    }

    // Dynamic research analysis & quality check in document mode
    if (_documentMode && !_clarificationsConfirmed && !_showAdditionalInfoInterface) {
      setState(() => _isAnalyzing = true);
      try {
        final analysis = await widget.generationApi.analyzeResearch(
          ResearchAnalysisRequestPayload(
            sourceMaterial: _controllers['source_draft']!.text,
            titleHint: _controllers['title']!.text.trim().isNotEmpty
                ? _controllers['title']!.text.trim()
                : null,
            userGuidance: (_controllers['description']?.text.trim() ?? '').isNotEmpty
                ? _controllers['description']!.text.trim()
                : null,
          ),
        );
        _analysisResponse = analysis;
        _isAnalyzing = false;

        if ((_controllers['title']!.text.trim().isEmpty ||
                _controllers['title']!.text.trim() == 'Scientific Research Study') &&
            analysis.inferredTitle.isNotEmpty) {
          _controllers['title']!.text = analysis.inferredTitle;
        }

        if (_controllers['research_field']!.text.trim().isEmpty &&
            analysis.inferredField.isNotEmpty) {
          _controllers['research_field']!.text = analysis.inferredField;
        }
        if (_controllers['research_question']!.text.trim().isEmpty &&
            analysis.inferredQuestion.isNotEmpty) {
          _controllers['research_question']!.text = analysis.inferredQuestion;
        }
        if (_controllers['objectives']!.text.trim().isEmpty &&
            analysis.inferredObjectives.isNotEmpty) {
          _controllers['objectives']!.text = analysis.inferredObjectives.join('\n');
        }
        if (_controllers['methodology']!.text.trim().isEmpty &&
            analysis.methodologySummary != null &&
            analysis.methodologySummary!.trim().isNotEmpty) {
          _controllers['methodology']!.text = analysis.methodologySummary!.trim();
          _statuses['methodology_status'] = 'provided';
        }
        if (_controllers['dataset_or_materials']!.text.trim().isEmpty &&
            analysis.datasetSummary != null &&
            analysis.datasetSummary!.trim().isNotEmpty) {
          _controllers['dataset_or_materials']!.text = analysis.datasetSummary!.trim();
          _statuses['dataset_or_materials_status'] = 'provided';
        }
        if (_controllers['results']!.text.trim().isEmpty &&
            analysis.resultsSummary != null &&
            analysis.resultsSummary!.trim().isNotEmpty) {
          _controllers['results']!.text = analysis.resultsSummary!.trim();
          _statuses['results_status'] = 'provided';
        }
        if (_controllers['limitations']!.text.trim().isEmpty &&
            analysis.limitationsSummary != null &&
            analysis.limitationsSummary!.trim().isNotEmpty) {
          _controllers['limitations']!.text = analysis.limitationsSummary!.trim();
          _statuses['limitations_status'] = 'provided';
        }

        if (_controllers['references']!.text.trim().isEmpty &&
            analysis.extractedReferences.isNotEmpty) {
          _controllers['references']!.text =
              analysis.extractedReferences.map((r) => r.text).join('\n');
        }

        if (analysis.requiresClarification) {
          setState(() {
            _showAdditionalInfoInterface = true;
            _generationPhase = GenerationPhase.ready;
          });
          _showMessage(
            'The AI identified essential clarification questions or warnings. Please review below.',
            isError: false,
          );
          return;
        }
      } on GenerationApiFailure catch (failure) {
        debugPrint('analyzeResearch failed: $failure');
        if (!mounted) return;
        _isAnalyzing = false;
        final isBlockingFailure = const {
          GenerationFailureCode.unauthenticated,
          GenerationFailureCode.forbidden,
          GenerationFailureCode.rateLimited,
          GenerationFailureCode.validationError,
          GenerationFailureCode.inputTooLarge,
        }.contains(failure.code);
        if (isBlockingFailure) {
          setState(() {
            _generationFailure = failure;
            _generationPhase = GenerationPhase.recoverableFailure;
          });
          _showMessage(failure.supportDetail, isError: true);
          return;
        }
        setState(() {
          _analysisWarningMessage =
              'Pre-analysis skipped (${failure.userMessage}${failure.requestId != null ? ' Request ID: ${failure.requestId}' : ''}).';
        });
      } catch (e) {
        debugPrint('analyzeResearch unexpected error: $e');
        if (!mounted) return;
        _isAnalyzing = false;
        setState(() {
          _analysisWarningMessage =
              'Pre-analysis could not complete; proceeding directly to manuscript generation.';
        });
      }
    }

    // Merge any clarification answers
    final clarificationsBuf = StringBuffer();
    for (final entry in _clarificationControllers.entries) {
      final answer = entry.value.text.trim();
      if (answer.isNotEmpty) {
        final q = _analysisResponse?.questions
            .cast<ClarificationQuestionPayload?>()
            .firstWhere(
              (ClarificationQuestionPayload? item) => item?.id == entry.key,
              orElse: () => null,
            );
        clarificationsBuf.writeln('Clarification on "${q?.question ?? entry.key}":');
        clarificationsBuf.writeln(answer);
        clarificationsBuf.writeln();
      }
    }
    var effectiveDraft = _controllers['source_draft']!.text;
    if (clarificationsBuf.isNotEmpty) {
      effectiveDraft = '$effectiveDraft\n\n=== RESEARCHER CLARIFICATIONS ===\n$clarificationsBuf';
    }
    if (_attachedFigures.isNotEmpty) {
      final figBuf = StringBuffer('\n\n=== RESEARCH FIGURES & ILLUSTRATIONS ===\n');
      for (final fig in _attachedFigures) {
        figBuf.writeln('Figure ID: ${fig['id']}');
        figBuf.writeln('Caption: ${fig['caption']}');
        if ((fig['description'] as String? ?? '').isNotEmpty) {
          figBuf.writeln('Description / Key Takeaways: ${fig['description']}');
        }
        figBuf.writeln('Marker to insert: ![${fig['caption']}](${fig['id']})');
      }
      effectiveDraft = '$effectiveDraft\n$figBuf';
    }

    late final GenerationRequest request;
    try {
      request = GenerationRequest.fromInputs(
        project: _buildContext(),
        sourceDraft: effectiveDraft,
      );
    } on FormatException catch (error) {
      setState(() => _generationPhase = GenerationPhase.ready);
      _showMessage(error.message, isError: true);
      return;
    }

    final requestEpoch = ++_generationEpoch;
    setState(() {
      _generationPhase = GenerationPhase.generating;
      _persistedVersionForResult = null;
      _manuscriptSaveFailed = false;
    });
    try {
      final result = await widget.generationApi.generate(request);
      if (!mounted || requestEpoch != _generationEpoch) return;
      setState(() {
        _generationResult = result;
        _generationFailure = null;
        _generationPhase = GenerationPhase.success;
      });
      final savedVersion = await _persistGeneratedPaper(result, showFailureBanner: true);
      if (!mounted || requestEpoch != _generationEpoch) return;
      setState(() {
        _persistedVersionForResult = savedVersion;
        _manuscriptSaveFailed = savedVersion == null;
      });
      await _showGeneratedPreview();
    } on GenerationApiFailure catch (failure) {
      debugPrint('GenerationApiFailure: $failure (${failure.userMessage})');
      if (!mounted || requestEpoch != _generationEpoch) return;
      setState(() {
        _generationFailure = failure;
        _generationResult = null;
        _persistedVersionForResult = null;
        _generationPhase = GenerationPhase.recoverableFailure;
      });
    } on Object catch (e, st) {
      debugPrint('Unexpected generation failure: $e\n$st');
      if (!mounted || requestEpoch != _generationEpoch) return;
      setState(() {
        _generationFailure = const GenerationApiFailure(
          code: GenerationFailureCode.unknown,
        );
        _generationResult = null;
        _persistedVersionForResult = null;
        _generationPhase = GenerationPhase.recoverableFailure;
      });
    }
  }

  Future<void> _retryGeneration() async {
    final failure = _generationFailure;
    if (failure == null || _generationPhase == GenerationPhase.generating) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Send another generation request?'),
        content: Text(failure.retryNotice),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Retry'),
          ),
        ],
      ),
    );
    if (confirmed == true && mounted) await _generate();
  }

  Future<void> _showGeneratedPreview() async {
    final result = _generationResult;
    if (result == null || !mounted) return;
    final action = await showDialog<_GenerationReviewAction>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Review generated draft'),
        content: SizedBox(
          width: 560,
          child: SingleChildScrollView(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(result.response.paper.title, style: Theme.of(context).textTheme.titleMedium),
                if (result.response.paper.abstractText.isNotEmpty) ...[
                  const SizedBox(height: 12),
                  Text(result.response.paper.abstractText),
                ],
                const SizedBox(height: 16),
                for (final section in result.response.paper.sections) ...[
                  Text(section.heading, style: Theme.of(context).textTheme.titleSmall),
                  const SizedBox(height: 4),
                  Text(section.content.isEmpty ? '[No content supplied]' : _previewText(section.content)),
                  const SizedBox(height: 12),
                ],
                if (result.response.reviewWarnings.isNotEmpty) ...[
                  Text('Review warnings', style: Theme.of(context).textTheme.titleSmall),
                  for (final warning in result.response.reviewWarnings)
                    Padding(
                      padding: const EdgeInsets.only(top: 8),
                      child: Text('${warning.severity.toUpperCase()}: ${warning.message}'),
                    ),
                ],
                if (result.requestId != null) ...[
                  const SizedBox(height: 16),
                  Text('Request ID: ${result.requestId}', style: Theme.of(context).textTheme.bodySmall),
                ],
                const SizedBox(height: 12),
                Text(
                  _persistedVersionForResult != null
                      ? 'Saved automatically as Version ${_persistedVersionForResult!.versionNumber} on this device.'
                      : 'Local database save failed. Choose “Retry Save” to store this paper on device.',
                  style: Theme.of(context).textTheme.bodySmall?.copyWith(
                    color: _persistedVersionForResult != null
                        ? Colors.green.shade800
                        : Theme.of(context).colorScheme.error,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ],
            ),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, _GenerationReviewAction.keepEditing),
            child: const Text('Keep editing'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, _GenerationReviewAction.savePaper),
            child: Text(_persistedVersionForResult != null ? 'Save generated paper' : 'Retry Save'),
          ),
        ],
      ),
    );
    if (!mounted) return;
    if (action == _GenerationReviewAction.keepEditing) {
      setState(() {
        _generationPhase = GenerationPhase.ready;
      });
    } else if (action == _GenerationReviewAction.savePaper) {
      await _acceptGeneratedPaper(result);
    }
  }

  Map<String, dynamic> _embedFiguresInPaper(
    Map<String, dynamic> paperJson,
    List<Map<String, dynamic>> figures,
  ) {
    if (figures.isEmpty) return paperJson;
    final copy = Map<String, dynamic>.from(paperJson);
    final rawSections = copy['sections'];
    if (rawSections is! List) return paperJson;

    final sections = rawSections
        .map((s) => Map<String, dynamic>.from(s as Map))
        .toList();

    // Map figure IDs to data URIs
    final figDataUriMap = <String, String>{};
    for (final fig in figures) {
      final figId = fig['id'] as String? ?? '';
      final b64 = fig['base64'] as String? ?? fig['data_uri'] as String? ?? '';
      if (figId.isNotEmpty && b64.isNotEmpty) {
        figDataUriMap[figId] = b64;
      }
    }

    // Step 1: Detect which figures are already embedded in sections and replace references if needed
    final placedFigureIds = <String>{};
    for (final s in sections) {
      String content = s['content'] as String? ?? '';
      for (final fig in figures) {
        final figId = fig['id'] as String? ?? '';
        final b64 = figDataUriMap[figId] ?? '';
        if (figId.isNotEmpty && content.contains('($figId)')) {
          placedFigureIds.add(figId);
          if (b64.isNotEmpty) {
            content = content.replaceAll('($figId)', '($b64)');
          }
        }
      }
      s['content'] = content;
    }

    // Step 2: Contextually inject any unplaced figures across target sections (ANTI-BUNDLING)
    final unplacedFigures = figures.where((f) {
      final figId = f['id'] as String? ?? '';
      return !placedFigureIds.contains(figId);
    }).toList();

    if (unplacedFigures.isNotEmpty && sections.isNotEmpty) {
      // Find candidate sections
      final methodIdx = sections.indexWhere((s) {
        final sid = (s['id'] as String? ?? '').toLowerCase();
        return sid.contains('method') || sid.contains('approach') || sid.contains('system');
      });
      final resultsIdx = sections.indexWhere((s) {
        final sid = (s['id'] as String? ?? '').toLowerCase();
        return sid.contains('result') || sid.contains('eval') || sid.contains('experiment');
      });

      final effectiveMethodIdx = methodIdx >= 0 ? methodIdx : 0;
      final effectiveResultsIdx = resultsIdx >= 0 ? resultsIdx : (sections.length > 1 ? 1 : 0);

      // Distribute unplaced figures across target sections
      final sectionBuckets = <int, List<Map<String, dynamic>>>{};
      for (final fig in unplacedFigures) {
        final targetSectionId = fig['section_id'] as String? ?? fig['related_section'] as String?;
        int targetIdx = -1;
        if (targetSectionId != null && targetSectionId.isNotEmpty) {
          targetIdx = sections.indexWhere((s) => s['id'] == targetSectionId);
        }
        if (targetIdx < 0) {
          final name = (fig['name'] as String? ?? fig['caption'] as String? ?? '').toLowerCase();
          final category = (fig['category'] as String? ?? '').toLowerCase();
          if (category == 'flowchart' || category == 'architecture_diagram' || name.contains('flowchart') || name.contains('architecture') || name.contains('method')) {
            targetIdx = effectiveMethodIdx;
          } else {
            targetIdx = effectiveResultsIdx;
          }
        }
        (sectionBuckets[targetIdx] ??= []).add(fig);
      }

      // Inject into each section without bundling
      for (final entry in sectionBuckets.entries) {
        final secIdx = entry.key;
        final figsToInject = entry.value;
        final target = sections[secIdx];
        final rawContent = target['content'] as String? ?? '';
        final paragraphs = rawContent.split('\n\n').where((p) => p.trim().isNotEmpty).toList();

        final buf = StringBuffer();
        final pCount = paragraphs.length;
        final stride = (pCount / (figsToInject.length + 1)).clamp(1, 10).toInt();

        var injectedIdx = 0;
        for (var pIdx = 0; pIdx < pCount; pIdx++) {
          buf.writeln(paragraphs[pIdx]);
          buf.writeln();

          final shouldInjectHere =
              injectedIdx < figsToInject.length &&
              ((pIdx + 1) % stride == 0 || pIdx == pCount - 1);
          if (shouldInjectHere) {
            final injectCount = pIdx == pCount - 1 ? figsToInject.length : injectedIdx + 1;
            while (injectedIdx < injectCount) {
              final fig = figsToInject[injectedIdx];
              final caption = fig['caption'] as String? ?? 'Figure';
              final b64 = fig['base64'] as String? ?? fig['data_uri'] as String? ?? '';
              final figId = fig['id'] as String? ?? 'fig_${injectedIdx + 1}';
              final src = b64.isNotEmpty ? b64 : figId;

              buf.writeln('As illustrated in the following presentation, the structural characteristics are detailed below.\n');
              buf.writeln('![$caption]($src)\n');
              buf.writeln('The contextual components formalize operational interactions, providing structural grounding for subsequent technical evaluation.\n');
              injectedIdx++;
            }
          }
        }

        if (paragraphs.isEmpty) {
          for (final fig in figsToInject) {
            final caption = fig['caption'] as String? ?? 'Figure';
            final b64 = fig['base64'] as String? ?? fig['data_uri'] as String? ?? '';
            final figId = fig['id'] as String? ?? '';
            final src = b64.isNotEmpty ? b64 : figId;
            buf.writeln('![$caption]($src)\n');
          }
        }

        target['content'] = buf.toString().trim();
      }
    }

    copy['sections'] = sections;

    // Attach structured figures to paper
    final structuredList = <Map<String, dynamic>>[];
    for (var i = 0; i < figures.length; i++) {
      final pf = ProjectFigure.fromMap(figures[i], projectId: widget.project.id, defaultNumber: i + 1);
      structuredList.add(pf.toStructuredFigureMap());
    }
    copy['figures'] = structuredList;

    return copy;
  }

  Future<PaperVersion?> _persistGeneratedPaper(
    GenerationResult result, {
    bool showFailureBanner = false,
  }) async {
    try {
      if (_isDirty && _validateContext() == null) {
        await _save(showMessage: false);
      }
      final enrichedPaper = _embedFiguresInPaper(
        result.response.paper.toJson(),
        _attachedFigures,
      );
      enrichedPaper['page_layout'] = _pageLayout;
      enrichedPaper['document_template'] = _documentTemplate;
      if (_includeReviewNotesAppendix) {
        enrichedPaper['include_review_notes_appendix'] = true;
      }
      if (_documentTemplate == 'ieeetran_research_article') {
        enrichedPaper['include_index_terms'] = _includeIndexTerms;
        if (_preprintOverlayEnabled) {
          enrichedPaper['preprint_overlay'] = {
            'enabled': true,
            if (_arxivIdController.text.trim().isNotEmpty)
              'arxiv_id': _arxivIdController.text.trim(),
            if (_arxivVersionController.text.trim().isNotEmpty)
              'version': _arxivVersionController.text.trim(),
            if (_arxivSubjectController.text.trim().isNotEmpty)
              'subject_classification': _arxivSubjectController.text.trim(),
            if (_arxivDateController.text.trim().isNotEmpty)
              'submission_date': _arxivDateController.text.trim(),
          };
        }
      }
      if (_authors.isNotEmpty &&
          (enrichedPaper['authors'] == null || (enrichedPaper['authors'] as List).isEmpty)) {
        enrichedPaper['authors'] = _authors.map((a) => a.toJson()).toList();
      }
      if (_affiliations.isNotEmpty &&
          (enrichedPaper['affiliations'] == null ||
              (enrichedPaper['affiliations'] as List).isEmpty)) {
        enrichedPaper['affiliations'] = _affiliations.map((a) => a.toJson()).toList();
      }
      final sourceRevisionId = LocalProjectRepository.computeSourceRevisionId(
        sourceDraft: _currentProject.sourceDraft,
        projectContext: _currentProject.projectContext,
        figureFingerprints: _attachedFigures
            .map(
              (f) => '${f['id'] ?? ''}:${f['storage_key'] ?? ''}:${f['caption'] ?? ''}',
            )
            .toList(growable: false),
      );
      final existingVersions = await widget.repository.listPaperVersions(_currentProject.id);
      final PaperGenerationType generationType;
      if (existingVersions.isEmpty) {
        generationType = PaperGenerationType.initialGeneration;
      } else {
        final previous = existingVersions.last;
        if (previous.sourceRevisionId != null &&
            previous.sourceRevisionId != sourceRevisionId) {
          generationType = PaperGenerationType.sourceUpdatedGeneration;
        } else if (previous.paperFormat != _documentTemplate ||
            previous.citationStyle != _citationStyle) {
          generationType = PaperGenerationType.formatRegeneration;
        } else {
          generationType = PaperGenerationType.fullRegeneration;
        }
      }
      final savedVersion = await widget.repository.savePaperVersion(
        projectId: _currentProject.id,
        manuscriptId: _currentProject.id,
        versionTitle: result.response.paper.title,
        schemaVersion: result.response.paper.schemaVersion,
        paper: enrichedPaper,
        origin: PaperVersionOrigin.generation,
        generationStatus: result.response.meta.completionStatus ?? 'completed',
        generationType: generationType,
        paperFormat: _documentTemplate,
        citationStyle: _citationStyle,
        sourceRevisionId: sourceRevisionId,
        metadata: {
          'generation_id': result.response.generationId,
          'provider_name': result.response.meta.providerName,
          'model_name': result.response.meta.modelName,
          if (result.requestId != null) 'request_id': result.requestId,
          if (result.response.meta.requestedWords != null)
            'requested_words': result.response.meta.requestedWords,
          if (result.response.meta.generatedWords != null)
            'generated_words': result.response.meta.generatedWords,
          if (result.response.meta.wordsPerSection != null)
            'words_per_section': result.response.meta.wordsPerSection,
          if (result.response.meta.completionStatus != null)
            'completion_status': result.response.meta.completionStatus,
          if (result.response.meta.missingSections != null)
            'missing_sections': result.response.meta.missingSections,
          if (result.response.meta.evidenceRestrictions != null)
            'evidence_restrictions': result.response.meta.evidenceRestrictions,
        },
      );
      final refreshed = await widget.repository.getProject(_currentProject.id);
      if (mounted) {
        setState(() {
          if (refreshed != null) _currentProject = refreshed;
          _versions = widget.repository.listPaperVersions(_currentProject.id);
          _persistedVersionForResult = savedVersion;
          _manuscriptSaveFailed = false;
        });
      }
      return savedVersion;
    } on Object catch (e, st) {
      debugPrint('Failed to persist generated manuscript: $e\n$st');
      if (mounted) {
        setState(() {
          _persistedVersionForResult = null;
          _manuscriptSaveFailed = true;
        });
        if (showFailureBanner) {
          _showMessage(
            'Save failed: generated paper kept in memory. Tap Retry Save to store it.',
            isError: true,
          );
        }
      }
      return null;
    }
  }

  Future<void> _acceptGeneratedPaper(GenerationResult result) async {
    final existing = _persistedVersionForResult;
    if (existing != null &&
        existing.metadata?['generation_id'] == result.response.generationId) {
      if (!mounted) return;
      setState(() {
        _versions = widget.repository.listPaperVersions(_currentProject.id);
        _generationPhase = GenerationPhase.ready;
        _generationResult = null;
        _manuscriptSaveFailed = false;
      });
      _showMessage('Generated paper saved as a new version on this device.');
      return;
    }

    final savedVersion = await _persistGeneratedPaper(result, showFailureBanner: false);
    if (!mounted) return;
    if (savedVersion != null) {
      setState(() {
        _versions = widget.repository.listPaperVersions(_currentProject.id);
        _generationPhase = GenerationPhase.ready;
        _generationResult = null;
        _manuscriptSaveFailed = false;
      });
      _showMessage('Generated paper saved as a new version on this device.');
    } else {
      setState(() {
        _generationPhase = GenerationPhase.ready;
        _manuscriptSaveFailed = true;
      });
      _showMessage(
        'Save failed. Generated paper retained in memory; your previous saved paper remains current.',
        isError: true,
      );
    }
  }

  String _previewText(String content) => content.length <= 500
      ? content
      : '${content.substring(0, 500)}…';

  Future<void> _requestLeave() async {
    if (_fingerprint() == _initialFingerprint) {
      await _popPage();
      return;
    }
    final choice = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Unsaved project changes'),
        content: const Text(
          'Save your changes before leaving, discard them, or keep editing.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, 'stay'),
            child: const Text('Keep editing'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context, 'discard'),
            child: const Text('Discard changes'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, 'save'),
            child: const Text('Save and leave'),
          ),
        ],
      ),
    );
    if (!mounted) return;
    if (choice == 'discard') await _popPage();
    if (choice == 'save' && await _save(showMessage: false) && mounted) {
      await _popPage();
    }
  }

  Future<void> _popPage() async {
    if (!mounted) return;
    setState(() => _allowPop = true);
    await WidgetsBinding.instance.endOfFrame;
    if (mounted) Navigator.of(context).pop();
  }

  Future<void> _deleteProject() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Delete this project?'),
        content: const Text(
          'This permanently deletes the project and its saved version history. There is no cloud backup or recovery.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    try {
      await widget.repository.deleteProject(widget.project.id);
      await _popPage();
    } on Object {
      if (mounted) {
        _showMessage(
          'The project could not be deleted. Please try again.',
          isError: true,
        );
      }
    }
  }

  Future<PickedSource?> _pickSource() async {
    final result = await FilePicker.pickFiles(
      type: FileType.custom,
      allowedExtensions: ['txt', 'md', 'markdown', 'docx'],
    );
    if (result.isEmpty) return null;
    final file = result.single;
    return (name: file.name, bytes: await file.readAsBytes());
  }

  Future<void> _importFiles() async {
    setState(() {
      _importing = true;
      _importMessage = null;
      _importError = false;
    });
    try {
      if (widget.sourcePicker != null) {
        final picked = await widget.sourcePicker!();
        if (picked == null || !mounted) {
          if (mounted) setState(() => _importing = false);
          return;
        }
        if (picked.bytes.isEmpty) {
          setState(() {
            _importError = true;
            _importMessage = 'The uploaded file is empty. Please provide research material.';
            _importing = false;
          });
          return;
        }

        final ext = picked.name.split('.').last.toLowerCase();
        final isImage = const {'png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp'}.contains(ext);

        final imported = const SourceDocumentImporter().importBytes(
          fileName: picked.name,
          bytes: picked.bytes,
          allowPdf: true,
        );

        if (isImage) {
          final mediaType = switch (ext) {
            'jpg' || 'jpeg' => 'image/jpeg',
            'webp' => 'image/webp',
            'gif' => 'image/gif',
            'bmp' => 'image/bmp',
            _ => 'image/png',
          };
          final b64 = 'data:$mediaType;base64,${base64Encode(picked.bytes)}';
          final figNumber = _nextFigureNumber();
          final cleanName = picked.name
              .replaceAll(RegExp(r'\.[a-zA-Z0-9]+$'), '')
              .replaceAll(RegExp(r'[-_]'), ' ')
              .trim();
          final titleName = cleanName
              .split(' ')
              .where((w) => w.isNotEmpty)
              .map((w) => w[0].toUpperCase() + w.substring(1))
              .join(' ');

          _attachedFigures.add({
            'id': 'fig_$figNumber',
            'name': picked.name,
            'caption': 'Figure $figNumber: $titleName',
            'description': 'Visual research material: $titleName ($ext).',
            'base64': b64,
            'bytes': picked.bytes,
          });

          if (_controllers['title']!.text.trim().isEmpty ||
              _controllers['title']!.text.trim() == 'Scientific Research Study') {
            _controllers['title']!.text = titleName;
          }
          if ((_controllers['description']?.text.trim() ?? '').isEmpty) {
            _controllers['description']!.text =
                'Investigation and manuscript synthesis based on uploaded figure: ${picked.name}.';
          }
        }

        setState(() {
          _attachedFiles.clear();
          _attachedFiles.add((name: picked.name, size: picked.bytes.length));
          _controllers['source_draft']!.text = imported.text;
          _importMessage = isImage
              ? 'Processed and attached 1 figure (${picked.name}) into research material.'
              : 'Imported ${picked.name} (${imported.text.length} characters).';
          _importing = false;
          _analysisResponse = null;
          _showAdditionalInfoInterface = false;
        });
        return;
      }

      final result = await FilePicker.pickFiles(
        type: FileType.custom,
        allowedExtensions: [
          'txt', 'md', 'markdown', 'docx', 'pdf',
          'png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp',
        ],
      );
      if (result.isEmpty || !mounted) {
        if (mounted) setState(() => _importing = false);
        return;
      }

      final filesToProcess = <({String fileName, Uint8List bytes, String? contentType})>[];
      final newlyAddedFigures = <Map<String, dynamic>>[];
      int imagesAdded = 0;

      for (final file in result) {
        Uint8List? bytes;
        try {
          bytes = await file.readAsBytes();
        } catch (e) {
          debugPrint('Failed to read file ${file.name} as bytes: $e');
        }
        if (bytes == null || bytes.isEmpty) {
          continue;
        }

        final ext = file.name.split('.').last.toLowerCase();
        final isImage = const {'png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp'}.contains(ext);

        if (isImage) {
          final mediaType = switch (ext) {
            'jpg' || 'jpeg' => 'image/jpeg',
            'webp' => 'image/webp',
            'gif' => 'image/gif',
            'bmp' => 'image/bmp',
            _ => 'image/png',
          };
          final b64 = 'data:$mediaType;base64,${base64Encode(bytes)}';
          final figNumber = _nextFigureNumber();
          final cleanName = file.name
              .replaceAll(RegExp(r'\.[a-zA-Z0-9]+$'), '')
              .replaceAll(RegExp(r'[-_]'), ' ')
              .trim();
          final titleName = cleanName
              .split(' ')
              .where((w) => w.isNotEmpty)
              .map((w) => w[0].toUpperCase() + w.substring(1))
              .join(' ');

          final figMap = {
            'id': 'fig_$figNumber',
            'name': file.name,
            'caption': 'Figure $figNumber: $titleName',
            'description': 'Visual research material: $titleName ($ext).',
            'base64': b64,
            'bytes': bytes,
          };
          _attachedFigures.add(figMap);
          newlyAddedFigures.add(figMap);
          imagesAdded++;
        } else {
          filesToProcess.add((fileName: file.name, bytes: bytes, contentType: null));
        }
      }

      if (filesToProcess.isEmpty && imagesAdded > 0) {
        final imageDossier = StringBuffer();
        for (final fig in newlyAddedFigures) {
          if (imageDossier.isNotEmpty) imageDossier.write('\n\n');
          imageDossier.writeln('=== RESEARCH FIGURE: ${fig['name']} ===');
          imageDossier.writeln('Caption: ${fig['caption']}');
          imageDossier.writeln('Marker: ![${fig['caption']}](${fig['id']})');
          imageDossier.writeln('Visual Research Material: Attached empirical figure and experimental evidence representing ${fig['caption']}.');
        }

        final existingDraft = _controllers['source_draft']!.text.trim();
        final newDraft = existingDraft.isNotEmpty
            ? '$existingDraft\n\n$imageDossier'
            : imageDossier.toString();

        final firstTitle = newlyAddedFigures.first['caption'].toString().replaceFirst(RegExp(r'^Figure \d+:\s*'), '');
        if (_controllers['title']!.text.trim().isEmpty ||
            _controllers['title']!.text.trim() == 'Scientific Research Study') {
          _controllers['title']!.text = firstTitle;
        }
        if ((_controllers['description']?.text.trim() ?? '').isEmpty) {
          _controllers['description']!.text =
              'Investigation and manuscript synthesis based on uploaded research figures: ${newlyAddedFigures.map((f) => f['name']).join(', ')}.';
        }

        setState(() {
          for (final fig in newlyAddedFigures) {
            final b = fig['bytes'];
            final size = b is Uint8List ? b.length : (b is List ? b.length : 0);
            _attachedFiles.add((name: fig['name'] as String, size: size));
          }
          _controllers['source_draft']!.text = newDraft;
          _importMessage = 'Processed and attached $imagesAdded figure${imagesAdded == 1 ? '' : 's'} into research material.';
          _importError = false;
          _importing = false;
          _analysisResponse = null;
          _showAdditionalInfoInterface = false;
        });
        return;
      }

      if (filesToProcess.isEmpty) {
        setState(() {
          _importError = true;
          _importMessage = 'The selected file(s) could not be read.';
          _importing = false;
        });
        return;
      }

      final imported = const SourceDocumentImporter().importMultipleFiles(
        filesToProcess,
      );

      final combinedTextBuf = StringBuffer(imported.text);
      if (newlyAddedFigures.isNotEmpty) {
        combinedTextBuf.writeln('\n\n=== ATTACHED RESEARCH FIGURES ===');
        for (final fig in newlyAddedFigures) {
          combinedTextBuf.writeln('=== RESEARCH FIGURE: ${fig['name']} ===');
          combinedTextBuf.writeln('Caption: ${fig['caption']}');
          combinedTextBuf.writeln('Marker: ![${fig['caption']}](${fig['id']})');
          combinedTextBuf.writeln('Visual Research Material: Attached empirical figure and experimental evidence representing ${fig['caption']}.');
          combinedTextBuf.writeln();
        }
      }

      setState(() {
        _attachedFiles.clear();
        for (final f in filesToProcess) {
          _attachedFiles.add((name: f.fileName, size: f.bytes.length));
        }
        for (final fig in newlyAddedFigures) {
          final b = fig['bytes'];
          final size = b is Uint8List ? b.length : (b is List ? b.length : 0);
          _attachedFiles.add((name: fig['name'] as String, size: size));
        }
        _controllers['source_draft']!.text = combinedTextBuf.toString();
        final docMsg = filesToProcess.length == 1
            ? 'Imported ${filesToProcess.first.fileName} (${imported.text.length} characters)'
            : 'Imported ${filesToProcess.length} files (${imported.text.length} characters)';
        _importMessage = imagesAdded > 0
            ? '$docMsg and processed $imagesAdded figure${imagesAdded == 1 ? '' : 's'} into research material.'
            : '$docMsg.';
        _importing = false;
        _analysisResponse = null;
        _showAdditionalInfoInterface = false;
      });
    } on SourceImportException catch (e) {
      if (mounted) {
        setState(() {
          _importError = true;
          _importMessage = e.message;
          _importing = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _importError = true;
          _importMessage = 'Could not process file: $e';
          _importing = false;
        });
      }
    }
  }

  Future<void> _importSource({bool autoFillAll = false, bool? allowPdf}) async {
    setState(() {
      _importing = true;
      _importMessage = null;
      _importError = false;
    });
    try {
      final picked = await (widget.sourcePicker ?? _pickSource)();
      if (picked == null || !mounted) {
        if (mounted) setState(() => _importing = false);
        return;
      }
      final imported = const SourceDocumentImporter().importBytes(
        fileName: picked.name,
        bytes: picked.bytes,
        allowPdf: allowPdf ?? false,
      );

      if (autoFillAll) {
        final extracted = const DocumentProjectExtractor().extract(
          fileName: picked.name,
          rawText: imported.text,
        );
        _controllers['title']!.text = extracted.title;
        _controllers['research_field']!.text = extracted.researchField;
        _controllers['research_question']!.text = extracted.researchQuestion;
        _controllers['objectives']!.text = extracted.objectives.join('\n');
        _controllers['claimed_contribution']!.text = extracted.claimedContribution;
        if (extracted.methodology != null && extracted.methodology!.isNotEmpty) {
          _controllers['methodology']!.text = extracted.methodology!;
        }
        if (extracted.results != null && extracted.results!.isNotEmpty) {
          _controllers['results']!.text = extracted.results!;
        }
        if (extracted.limitations != null && extracted.limitations!.isNotEmpty) {
          _controllers['limitations']!.text = extracted.limitations!;
        }
        _controllers['source_draft']!.text = extracted.sourceDraft;
        if (extracted.references.isNotEmpty) {
          _controllers['references']!.text = extracted.references.join('\n');
        }
        _statuses['methodology_status'] = extracted.methodologyStatus;
        _statuses['dataset_or_materials_status'] = extracted.datasetStatus;
        _statuses['results_status'] = extracted.resultsStatus;
        _statuses['limitations_status'] = extracted.limitationsStatus;

        await _save(showMessage: false);
        if (!mounted) return;
        setState(() {
          _importing = false;
          _fieldErrors.clear();
          _importMessage =
              'Extracted research inputs from "${picked.name}". Ready to generate paper!';
          _importedSummaryDetails =
              'Extracted: "${picked.name}" (${imported.text.length} chars) · Suggested title: "${extracted.title}". Notice: Populated fields are heuristic suggestions from document structure; inspect and edit them before generation.';
        });
        _showMessage('Information extracted from ${picked.name} and auto-populated!');
        return;
      }

      final existing = _controllers['source_draft']!.text;
      var replace = existing.isEmpty;
      if (existing.isNotEmpty) {
        final choice = await showDialog<String>(
          context: context,
          builder: (context) => AlertDialog(
            title: const Text('Add imported text?'),
            content: const Text(
              'Replace the current draft or append the imported text?',
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(context, 'cancel'),
                child: const Text('Cancel'),
              ),
              TextButton(
                onPressed: () => Navigator.pop(context, 'append'),
                child: const Text('Append'),
              ),
              FilledButton(
                onPressed: () => Navigator.pop(context, 'replace'),
                child: const Text('Replace'),
              ),
            ],
          ),
        );
        if (!mounted || choice == 'cancel' || choice == null) {
          if (mounted) setState(() => _importing = false);
          return;
        }
        replace = choice == 'replace';
      }
      _controllers['source_draft']!.text = replace
          ? imported.text
          : '$existing\n\n${imported.text}';
      setState(() {
        _importing = false;
        _importMessage =
            'Imported ${picked.name}. Save the project to keep this draft.';
        _importedSummaryDetails =
            'Imported ${picked.name} (${imported.text.length} characters) into existing draft.';
      });
    } on SourceImportException catch (error) {
      if (mounted) {
        setState(() {
          _importing = false;
          _importMessage = error.message;
          _importedSummaryDetails = null;
          _importError = true;
        });
      }
    } on Object {
      if (mounted) {
        setState(() {
          _importing = false;
          _importMessage = 'The selected file could not be opened.';
          _importedSummaryDetails = null;
          _importError = true;
        });
      }
    }
  }

  void _showMessage(String message, {bool isError = false}) {
    final messenger = ScaffoldMessenger.of(context);
    messenger.hideCurrentSnackBar();
    messenger.showSnackBar(
      SnackBar(
        content: Text(message),
        backgroundColor: isError ? Theme.of(context).colorScheme.error : null,
      ),
    );
  }

  Future<void> _showSummary() async {
    final supplied = <String>[];
    final workNotConducted = <String>[];
    final infoNotAvailable = <String>[];
    final warnings = <String>[];

    if (_documentMode) {
      if (_controllers['title']!.text.trim().isNotEmpty) {
        supplied.add('Working title: "${_controllers['title']!.text.trim()}"');
      } else {
        warnings.add('Working title is missing.');
      }
      if ((_controllers['description']?.text.trim() ?? '').isNotEmpty) {
        supplied.add('Description provided');
      }
      if (_controllers['source_draft']!.text.trim().isNotEmpty) {
        supplied.add('Manuscript source text (${_controllers['source_draft']!.text.length} characters)');
      } else {
        warnings.add('No document text supplied yet.');
      }
      warnings.add('No user-supplied references; citations must not be assumed verified.');
    } else {
      if (_controllers['research_field']!.text.trim().isNotEmpty) {
        supplied.add('Research field');
      }
      if (_controllers['research_question']!.text.trim().isNotEmpty) {
        supplied.add('Research question');
      }
      if (_nonblankLines(_controllers['objectives']!.text).isNotEmpty) {
        supplied.add('Objectives');
      }
      if (_controllers['claimed_contribution']!.text.trim().isNotEmpty) {
        supplied.add('Claimed contribution');
      }
      if (_controllers['source_draft']!.text.trim().isNotEmpty) {
        supplied.add('Existing draft');
      }
      if (_nonblankLines(_controllers['references']!.text).isNotEmpty) {
        supplied.add('References');
      }
      for (final key in _statusChoices.keys) {
        final status = _statuses[key]!;
        final label = _label(_statusDetails[key]!);
        if (status == 'provided') {
          supplied.add('$label: ${_statusLabels[status]!.toLowerCase()}');
        } else if (status == 'not_conducted' || status == 'not_applicable') {
          workNotConducted.add('$label is explicitly ${_statusLabels[status]!.toLowerCase()}.');
        } else if (['not_available', 'not_collected', 'not_identified'].contains(status)) {
          infoNotAvailable.add('$label is explicitly ${_statusLabels[status]!.toLowerCase()}.');
        } else if (status == 'unknown') {
          infoNotAvailable.add('$label status is unknown; add the details or choose an explicit status.');
        }
      }

      if (_controllers['research_field']!.text.trim().isEmpty) {
        warnings.add('Research field is missing.');
      }
      if (_controllers['research_question']!.text.trim().isEmpty) {
        warnings.add('Research question is missing.');
      }
      if (_nonblankLines(_controllers['objectives']!.text).isEmpty) {
        warnings.add('No research objectives have been supplied.');
      }
      if (_controllers['claimed_contribution']!.text.trim().isEmpty) {
        warnings.add('No claimed contribution has been supplied.');
      }
      if (_controllers['source_draft']!.text.trim().isEmpty) {
        warnings.add('No existing draft has been supplied.');
      }
      if (_nonblankLines(_controllers['references']!.text).isEmpty) {
        warnings.add('No user-supplied references; citations must not be assumed verified.');
      }
    }

    await showDialog<void>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Before generation'),
        content: SizedBox(
          width: 520,
          child: SingleChildScrollView(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Supplied information (${supplied.length})',
                  style: Theme.of(context).textTheme.titleSmall?.copyWith(fontWeight: FontWeight.bold),
                ),
                const SizedBox(height: 6),
                Text(
                  supplied.isEmpty
                      ? 'No optional information supplied yet.'
                      : supplied.join(' · '),
                ),
                if (workNotConducted.isNotEmpty) ...[
                  const SizedBox(height: 14),
                  Text(
                    'Work explicitly not conducted (${workNotConducted.length})',
                    style: Theme.of(context).textTheme.titleSmall?.copyWith(
                          fontWeight: FontWeight.bold,
                          color: Colors.blueGrey.shade800,
                        ),
                  ),
                  const SizedBox(height: 6),
                  for (final item in workNotConducted)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 4),
                      child: Text('• $item'),
                    ),
                ],
                if (infoNotAvailable.isNotEmpty) ...[
                  const SizedBox(height: 14),
                  Text(
                    'Information not available (${infoNotAvailable.length})',
                    style: Theme.of(context).textTheme.titleSmall?.copyWith(
                          fontWeight: FontWeight.bold,
                          color: Colors.orange.shade800,
                        ),
                  ),
                  const SizedBox(height: 6),
                  for (final item in infoNotAvailable)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 4),
                      child: Text('• $item'),
                    ),
                ],
                const SizedBox(height: 14),
                Text(
                  'Review these points',
                  style: Theme.of(context).textTheme.titleSmall?.copyWith(fontWeight: FontWeight.bold),
                ),
                const SizedBox(height: 6),
                for (final warning in warnings)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 6),
                    child: Text('• $warning'),
                  ),
                const SizedBox(height: 10),
                Container(
                  padding: const EdgeInsets.all(8),
                  decoration: BoxDecoration(
                    color: Colors.grey.shade100,
                    borderRadius: BorderRadius.circular(6),
                  ),
                  child: Text(
                    'Target: $_targetWordCount words · ${_citationStyle.replaceAll('_', ' ')} citations · ${_pageLayout == 'two_column_academic' ? 'Two-Column Academic' : 'Single-Column'} · ${_requestedSections.length} sections',
                    style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600),
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  'This summary does not send your research anywhere.',
                  style: Theme.of(context).textTheme.bodySmall,
                ),
              ],
            ),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Done'),
          ),
        ],
      ),
    );
  }

  String _label(String key) => key
      .split('_')
      .map((part) => part[0].toUpperCase() + part.substring(1))
      .join(' ');

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: _allowPop,
    onPopInvokedWithResult: (didPop, _) {
      if (!didPop) _requestLeave();
    },
    child: Scaffold(
      appBar: AppBar(
        leading: IconButton(
          onPressed: _requestLeave,
          icon: const Icon(Icons.arrow_back),
          tooltip: 'Back',
        ),
        title: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Flexible(
              child: Text(
                'Research inputs',
                overflow: TextOverflow.ellipsis,
              ),
            ),
            const SizedBox(width: 8),
            Container(
              key: const ValueKey('project-save-status-badge'),
              padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
              decoration: BoxDecoration(
                color: _saving
                    ? Colors.blue.shade50
                    : (_isDirty ? Colors.amber.shade100 : Colors.green.shade50),
                borderRadius: BorderRadius.circular(4),
              ),
              child: Text(
                _saving ? 'Saving…' : (_isDirty ? 'Unsaved' : 'Saved'),
                style: TextStyle(
                  fontSize: 10,
                  fontWeight: FontWeight.bold,
                  color: _saving
                      ? Colors.blue.shade800
                      : (_isDirty ? Colors.amber.shade900 : Colors.green.shade800),
                ),
              ),
            ),
            if (_manuscriptSaveFailed && _generationResult != null) ...[
              const SizedBox(width: 6),
              InkWell(
                key: const ValueKey('manuscript-save-status-badge'),
                onTap: () => _acceptGeneratedPaper(_generationResult!),
                child: Container(
                  padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                  decoration: BoxDecoration(
                    color: Colors.red.shade50,
                    borderRadius: BorderRadius.circular(4),
                  ),
                  child: Text(
                    'Paper Save Failed · Retry',
                    style: TextStyle(
                      fontSize: 10,
                      fontWeight: FontWeight.bold,
                      color: Colors.red.shade800,
                    ),
                  ),
                ),
              ),
            ] else if (_persistedVersionForResult != null ||
                _currentProject.currentPaperVersionId != null) ...[
              const SizedBox(width: 6),
              Container(
                key: const ValueKey('manuscript-save-status-badge'),
                padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                decoration: BoxDecoration(
                  color: Colors.teal.shade50,
                  borderRadius: BorderRadius.circular(4),
                ),
                child: Text(
                  _persistedVersionForResult != null
                      ? 'Paper v${_persistedVersionForResult!.versionNumber} Saved'
                      : 'Paper Saved',
                  style: TextStyle(
                    fontSize: 10,
                    fontWeight: FontWeight.bold,
                    color: Colors.teal.shade800,
                  ),
                ),
              ),
            ],
          ],
        ),
        actions: [
          if (_persistedVersionForResult != null ||
              _currentProject.currentPaperVersionId != null)
            IconButton(
              key: const ValueKey('button-project-versions'),
              onPressed: _openManuscriptVersions,
              icon: const Icon(Icons.history),
              tooltip: 'Versions',
            ),
          IconButton(
            key: const ValueKey('button-upload-file-auto-fill-appbar'),
            onPressed: _importing ? null : () => _importSource(autoFillAll: true),
            icon: const Icon(Icons.auto_awesome),
            tooltip: 'Auto-fill from .txt or .md file',
          ),
          IconButton(
            onPressed: _deleteProject,
            icon: const Icon(Icons.delete_outline),
            tooltip: 'Delete project',
          ),
        ],
      ),
      body: Form(
        key: _formKey,
        child: ListView(
          controller: _scrollController,
          keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
          padding: const EdgeInsets.all(ResbudDesignTokens.pagePadding),
          children: [
            if (_documentMode) ..._buildDocumentModeWidgets()
            else ...[
              Text(
                'Project brief',
                style: Theme.of(context).textTheme.titleLarge,
              ),
            const SizedBox(height: 8),
            const Text(
              'Required research facts are checked on this device. “Unknown” means you have not supplied the information yet; the other status choices record an explicit answer.',
            ),
            const SizedBox(height: 16),
            _textField(
              'title',
              'Working title',
              maxLength: 300,
              requiredField: true,
            ),
            _textField(
              'research_field',
              'Research field',
              maxLength: 200,
              requiredField: true,
            ),
            _textField(
              'research_question',
              'Research question',
              maxLength: 4000,
              requiredField: true,
              minLines: 2,
            ),
            _textField(
              'objectives',
              'Objectives',
              helper: 'One objective per line (1–20).',
              maxLength: 20000,
              requiredField: true,
              minLines: 3,
            ),
            _textField(
              'claimed_contribution',
              'Claimed contribution',
              maxLength: 4000,
              minLines: 2,
            ),
            _buildAuthorsAndAffiliationsSection(),
            const SizedBox(height: 16),
            for (final key in _statusChoices.keys) _statusGroup(key),
            const SizedBox(height: 12),
            Text(
              'Draft and references',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                FilledButton.tonalIcon(
                  key: const ValueKey('button-upload-file-auto-fill'),
                  onPressed: _importing ? null : () => _importSource(autoFillAll: true),
                  icon: const Icon(Icons.auto_awesome),
                  label: Text(
                    _importing ? 'Processing file…' : 'Auto-Fill from File (.txt/.md)',
                  ),
                ),
                OutlinedButton.icon(
                  onPressed: _importing ? null : () => _importSource(autoFillAll: false),
                  icon: const Icon(Icons.file_open_outlined),
                  label: Text(
                    _importing ? 'Reading file…' : 'Import .txt or .docx',
                  ),
                ),
              ],
            ),
            if (_importMessage != null) ...[
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text(
                  _importMessage!,
                  style: TextStyle(
                    color: _importError
                        ? Theme.of(context).colorScheme.error
                        : Theme.of(context).colorScheme.primary,
                  ),
                ),
              ),
              if (!_importError && _importedSummaryDetails != null)
                Padding(
                  padding: const EdgeInsets.only(top: 6),
                  child: Container(
                    key: const ValueKey('import-summary-banner'),
                    padding: const EdgeInsets.all(8),
                    decoration: BoxDecoration(
                      color: Colors.blueGrey.shade50,
                      borderRadius: BorderRadius.circular(6),
                      border: Border.all(color: Colors.blueGrey.shade200),
                    ),
                    child: Text(
                      _importedSummaryDetails!,
                      style: Theme.of(context).textTheme.bodySmall?.copyWith(fontSize: 12),
                    ),
                  ),
                ),
            ],
            _textField(
              'source_draft',
              'Existing draft',
              helper:
                  'Paste or edit your source material. Maximum 50,000 characters.',
              maxLength: 50000,
              requiredField: true,
              minLines: 8,
            ),
            _textField(
              'references',
              'User-supplied references',
              helper:
                  'One reference per line, up to 50 references (2,000 characters each).',
              maxLength: 50000,
              minLines: 3,
            ),
            const SizedBox(height: 12),
            Text(
              'Paper preferences',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            const SizedBox(height: 8),
            Text('Target word count: $_targetWordCount'),
            Slider(
              value: _targetWordCount.toDouble(),
              min: 500,
              max: 8000,
              divisions: 75,
              label: '$_targetWordCount',
              onChanged: (value) =>
                  setState(() => _targetWordCount = value.round()),
            ),
            DropdownButtonFormField<String>(
              key: const ValueKey('citation-style'),
              initialValue: _citationStyle,
              isExpanded: true,
              decoration: const InputDecoration(
                labelText: 'Citation preference',
              ),
              items: const [
                DropdownMenuItem(
                  value: 'user_supplied',
                  child: Text('Use supplied references', overflow: TextOverflow.ellipsis),
                ),
                DropdownMenuItem(value: 'apa_7', child: Text('APA 7', overflow: TextOverflow.ellipsis)),
                DropdownMenuItem(value: 'ieee', child: Text('IEEE', overflow: TextOverflow.ellipsis)),
                DropdownMenuItem(value: 'other', child: Text('Other', overflow: TextOverflow.ellipsis)),
              ],
              onChanged: (value) {
                if (value != null) setState(() => _citationStyle = value);
              },
            ),
            const SizedBox(height: 12),
            DropdownButtonFormField<String>(
              key: const ValueKey('template-selector-classic'),
              initialValue: _documentTemplate,
              isExpanded: true,
              decoration: const InputDecoration(
                labelText: 'Publication format / template',
              ),
              items: const [
                DropdownMenuItem(
                  value: 'default',
                  child: Text('Default Manuscript (Standard Academic)', overflow: TextOverflow.ellipsis),
                ),
                DropdownMenuItem(
                  value: 'ieee_conference',
                  child: Text('IEEE Conference Paper', overflow: TextOverflow.ellipsis),
                ),
                DropdownMenuItem(
                  value: 'ieeetran_research_article',
                  child: Text('IEEEtran Two-Column Research Paper', overflow: TextOverflow.ellipsis),
                ),
              ],
              onChanged: (value) {
                if (value != null) {
                  setState(() {
                    _documentTemplate = value;
                    if (value == 'ieee_conference' || value == 'ieeetran_research_article') {
                      _pageLayout = 'two_column_academic';
                      _citationStyle = 'ieee';
                    }
                  });
                }
              },
            ),
            const SizedBox(height: 12),
            DropdownButtonFormField<String>(
              key: const ValueKey('page-layout-selector-classic'),
              initialValue: _pageLayout,
              isExpanded: true,
              decoration: const InputDecoration(
                labelText: 'Document layout format',
              ),
              items: const [
                DropdownMenuItem(
                  value: 'single_column',
                  child: Text('Standard Single-Column'),
                ),
                DropdownMenuItem(
                  value: 'two_column_academic',
                  child: Text('Two-Column Academic (IEEE format)'),
                ),
              ],
              onChanged: (value) {
                if (value != null) setState(() => _pageLayout = value);
              },
            ),
            const SizedBox(height: 12),
            CheckboxListTile(
              key: const ValueKey('checkbox-include-review-notes-appendix-classic'),
              value: _includeReviewNotesAppendix,
              title: const Text('Include review notes appendix in exported document'),
              subtitle: const Text(
                'Adds unresolved research and editorial review notes as a separate appendix at the end of the document.',
              ),
              controlAffinity: ListTileControlAffinity.leading,
              contentPadding: EdgeInsets.zero,
              onChanged: (val) => setState(() => _includeReviewNotesAppendix = val ?? false),
            ),
            const SizedBox(height: 12),
            Text(
              'Desired sections',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            Wrap(
              spacing: 4,
              children: [
                for (final section in _baseSections)
                  FilterChip(
                    label: Text(_label(section)),
                    selected: _desiredSections.contains(section),
                    onSelected: (selected) => setState(() {
                      if (selected) {
                        if (_requestedSections.length < 15)
                          _desiredSections.add(section);
                      } else {
                        _desiredSections.remove(section);
                      }
                    }),
                  ),
              ],
            ),
            TextField(
              key: const ValueKey('input-custom-sections'),
              controller: _customSectionsController,
              maxLength: 1000,
              minLines: 2,
              maxLines: 3,
              decoration: const InputDecoration(
                labelText: 'Additional section IDs',
                helperText:
                    'Optional, one ID per line (for example: case_study_context).',
              ),
              onChanged: (_) => setState(() {}),
            ),
            if (_sectionError != null)
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Text(
                  _sectionError!,
                  style: TextStyle(color: Theme.of(context).colorScheme.error),
                ),
              ),
            const SizedBox(height: 16),
            Container(
              key: const ValueKey('privacy-transmission-card'),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: Colors.blueGrey.shade50,
                borderRadius: BorderRadius.circular(8),
                border: Border.all(color: Colors.blueGrey.shade200),
              ),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Icon(
                    Icons.privacy_tip_outlined,
                    size: 20,
                    color: Colors.blueGrey.shade700,
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      'Transmission Notice: Generating transmits your project facts, source material, and references to the configured model provider to synthesize your draft. Resbud does not store drafts on the server; your work remains saved locally on this device.',
                      style: Theme.of(context).textTheme.bodySmall?.copyWith(
                            fontSize: 12,
                            color: Colors.blueGrey.shade900,
                          ),
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 16),
            OutlinedButton.icon(
              onPressed: _showSummary,
              icon: const Icon(Icons.fact_check_outlined),
              label: const Text('Review before generation'),
            ),
            const SizedBox(height: 28),
            Text(
              'Saved versions',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            FutureBuilder<List<PaperVersion>>(
              future: _versions,
              builder: (context, snapshot) {
                if (snapshot.hasError) {
                  return const Text('Version history could not be loaded.');
                }
                if (!snapshot.hasData) {
                  return const LinearProgressIndicator();
                }
                if (snapshot.data!.isEmpty) {
                  return const Text('No paper versions saved yet.');
                }
                return Column(
                  children: [
                    for (final version in snapshot.data!)
                      ListTile(
                        key: ValueKey('version-${version.versionNumber}'),
                        contentPadding: EdgeInsets.zero,
                        title: Text('Version ${version.versionNumber}'),
                        subtitle: Text(
                          '${version.origin.name} · schema ${version.schemaVersion}',
                        ),
                        trailing: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            if (version.id == _currentProject.currentPaperVersionId)
                              const Padding(
                                padding: EdgeInsets.only(right: 8),
                                child: Icon(Icons.check_circle_outline, color: Colors.green),
                              ),
                            const Icon(Icons.chevron_right),
                          ],
                        ),
                        onTap: () async {
                          final latestProject =
                              await widget.repository.getProject(_currentProject.id) ?? _currentProject;
                          if (!mounted) return;
                          await Navigator.of(context).push<void>(
                            MaterialPageRoute<void>(
                              builder: (_) => PaperEditorPage(
                                repository: widget.repository,
                                generationApi: widget.generationApi,
                                project: latestProject,
                                initialVersion: version,
                                exportApi: widget.exportApi,
                                fileSaver: widget.fileSaver,
                              ),
                            ),
                          );
                          if (mounted) {
                            final updatedProj = await widget.repository.getProject(_currentProject.id);
                            if (!mounted) return;
                            setState(() {
                              if (updatedProj != null) _currentProject = updatedProj;
                              _versions = widget.repository.listPaperVersions(_currentProject.id);
                            });
                          }
                        },
                      ),
                  ],
                );
              },
            ),
            ],
            const SizedBox(height: 120),
          ],
        ),
      ),
      bottomNavigationBar: SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (_generationPhase == GenerationPhase.generating || _isAnalyzing)
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: Column(
                    children: [
                      const LinearProgressIndicator(),
                      const SizedBox(height: 4),
                      Text(
                        _isAnalyzing
                            ? 'Analyzing research material…'
                            : 'Generating paper draft — this may take a minute…',
                        textAlign: TextAlign.center,
                      ),
                    ],
                  ),
                ),
              if (_analysisWarningMessage != null)
                Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Text(
                    _analysisWarningMessage!,
                    style: TextStyle(
                      fontSize: 12,
                      color: Colors.amber.shade900,
                    ),
                    textAlign: TextAlign.center,
                  ),
                ),
              if (_generationPhase == GenerationPhase.recoverableFailure &&
                  _generationFailure != null)
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: Column(
                    children: [
                      Text(
                        _generationFailure!.supportDetail,
                        style: TextStyle(
                          color: Theme.of(context).colorScheme.error,
                        ),
                        textAlign: TextAlign.center,
                      ),
                      const SizedBox(height: 4),
                      TextButton(
                        onPressed: _retryGeneration,
                        child: const Text('Retry generation'),
                      ),
                    ],
                  ),
                ),
              LayoutBuilder(
                builder: (context, constraints) {
                  final isNarrow = constraints.maxWidth < 420;
                  final backButton = OutlinedButton(
                    onPressed: _requestLeave,
                    style: OutlinedButton.styleFrom(
                      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 8),
                      visualDensity: VisualDensity.compact,
                    ),
                    child: const Text('Back / cancel', maxLines: 1, overflow: TextOverflow.ellipsis),
                  );
                  final saveButton = FilledButton.icon(
                    onPressed: _saving ? null : () => _save(),
                    icon: const Icon(Icons.save_outlined, size: 18),
                    style: FilledButton.styleFrom(
                      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 8),
                      visualDensity: VisualDensity.compact,
                    ),
                    label: Text(
                      _saving ? 'Saving…' : 'Save project',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                  );
                  final generateButton = FilledButton.icon(
                    key: ValueKey(_documentMode ? 'button-generate-paper-docmode' : 'button-generate'),
                    onPressed: _generationPhase == GenerationPhase.generating || _saving || _isAnalyzing
                        ? null
                        : _generate,
                    style: FilledButton.styleFrom(
                      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 10),
                      visualDensity: VisualDensity.compact,
                    ),
                    icon: (_generationPhase == GenerationPhase.generating || _isAnalyzing)
                        ? const SizedBox(
                            width: 16,
                            height: 16,
                            child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                          )
                        : const Icon(Icons.auto_awesome_outlined, size: 18),
                    label: Text(
                      _isAnalyzing
                          ? 'Analyzing…'
                          : (_generationPhase == GenerationPhase.generating
                              ? 'Generating…'
                              : 'Generate'),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                  );

                  if (isNarrow) {
                    return Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Row(
                          children: [
                            Expanded(child: backButton),
                            const SizedBox(width: 8),
                            Expanded(child: saveButton),
                          ],
                        ),
                        const SizedBox(height: 8),
                        SizedBox(width: double.infinity, child: generateButton),
                      ],
                    );
                  }

                  return Row(
                    children: [
                      Expanded(child: backButton),
                      const SizedBox(width: 8),
                      Expanded(child: saveButton),
                      const SizedBox(width: 8),
                      Expanded(child: generateButton),
                    ],
                  );
                },
              ),
            ],
          ),
        ),
      ),
    ),
  );

  Widget _textField(
    String key,
    String label, {
    String? helper,
    String? hintText,
    required int maxLength,
    bool requiredField = false,
    int minLines = 1,
    int? maxLines,
  }) => Padding(
    padding: const EdgeInsets.only(bottom: 12),
    child: TextFormField(
      key: ValueKey('input-$key'),
      controller: _controllers[key],
      maxLength: maxLength,
      minLines: minLines,
      maxLines: maxLines ?? (minLines == 1 ? 1 : null),
      keyboardType: minLines > 1 ? null : TextInputType.text,
      decoration: InputDecoration(
        labelText: label,
        helperText: helper,
        hintText: hintText,
        errorText: _fieldErrors[key],
        alignLabelWithHint: minLines > 1,
      ),
      validator: (value) =>
          _fieldErrors[key] ??
          (requiredField && (value == null || value.trim().isEmpty)
              ? '$label is required.'
              : null),
      onChanged: (_) => setState(() {}),
    ),
  );

  Widget _statusGroup(String statusKey) {
    final detailKey = _statusDetails[statusKey]!;
    final status = _statuses[statusKey]!;
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              _label(detailKey),
              style: Theme.of(context).textTheme.titleMedium,
            ),
            DropdownButtonFormField<String>(
              key: ValueKey('status-$statusKey'),
              initialValue: status,
              decoration: const InputDecoration(labelText: 'Status'),
              items: [
                for (final choice in _statusChoices[statusKey]!)
                  DropdownMenuItem(
                    value: choice,
                    child: Text(_statusLabels[choice]!),
                  ),
              ],
              onChanged: (value) {
                if (value != null) setState(() => _statuses[statusKey] = value);
              },
            ),
            const SizedBox(height: 4),
            Text(
              status == 'unknown'
                  ? 'Unknown means no answer has been supplied yet.'
                  : 'This is an explicit status; it is different from leaving the field blank.',
              style: Theme.of(context).textTheme.bodySmall,
            ),
            if (status == 'provided')
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: _textField(
                  detailKey,
                  '${_label(detailKey)} details',
                  maxLength: switch (detailKey) {
                    'methodology' || 'results' => 12000,
                    _ => 8000,
                  },
                  requiredField: true,
                  minLines: 3,
                ),
              ),
            if (status != 'provided' &&
                _controllers[detailKey]!.text.isNotEmpty)
              TextButton(
                onPressed: () =>
                    setState(() => _controllers[detailKey]!.clear()),
                child: const Text('Clear optional details'),
              ),
          ],
        ),
      ),
    );
  }

  Future<(int, int)> _decodeImageDimensions(Uint8List bytes) async {
    try {
      final completer = Completer<ui.Image>();
      ui.decodeImageFromList(bytes, completer.complete);
      final img = await completer.future.timeout(const Duration(seconds: 2));
      final dims = (img.width, img.height);
      img.dispose();
      return dims;
    } catch (_) {
      return (0, 0);
    }
  }

  Future<void> _pickFigureImage() async {
    try {
      List<PlatformFile> pickedFiles = [];
      try {
        final result = await FilePicker.pickFiles(
          type: FileType.custom,
          allowedExtensions: ['png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp'],
        );
        pickedFiles = result;
      } catch (_) {
        final result = await FilePicker.pickFiles(type: FileType.image);
        pickedFiles = result;
      }

      if (pickedFiles.isEmpty || !mounted) return;

      int addedCount = 0;
      for (final file in pickedFiles) {
        Uint8List? bytes;
        try {
          bytes = await file.readAsBytes();
        } catch (e) {
          debugPrint('Failed to read file ${file.name} as bytes: $e');
        }
        if (bytes == null || bytes.isEmpty) continue;

        final ext = file.name.split('.').last.toLowerCase();
        final mediaType = switch (ext) {
          'jpg' || 'jpeg' => 'image/jpeg',
          'webp' => 'image/webp',
          'gif' => 'image/gif',
          'bmp' => 'image/bmp',
          _ => 'image/png',
        };
        final b64 = 'data:$mediaType;base64,${base64Encode(bytes)}';
        final figNumber = _nextFigureNumber();
        final stableId = ProjectFigure.generateStableFigureId();
        final (imgW, imgH) = await _decodeImageDimensions(bytes);
        final cleanName = file.name
            .replaceAll(RegExp(r'\.[a-zA-Z0-9]+$'), '')
            .replaceAll(RegExp(r'[-_]'), ' ')
            .trim();
        final titleName = cleanName
            .split(' ')
            .where((w) => w.isNotEmpty)
            .map((w) => w[0].toUpperCase() + w.substring(1))
            .join(' ');
        final defaultCap = _documentTemplate == 'ieeetran_research_article'
            ? 'Fig. $figNumber: $titleName'
            : 'Figure $figNumber: $titleName';
        final defaultPlacement =
            (imgW > 0 && imgH > 0 && (imgW / imgH) >= 1.8) ? 'full_width' : 'column_width';

        final persistedFig = ProjectFigure(
          id: stableId,
          figureId: stableId,
          projectId: _currentProject.id,
          figureNumber: figNumber,
          filename: file.name,
          mimeType: mediaType,
          width: imgW,
          height: imgH,
          fileSize: bytes.length,
          caption: defaultCap,
          altText: '$titleName scientific figure',
          placement: FigurePlacement.fromString(defaultPlacement),
          sourceProvenance: 'user_upload',
          storageKey: '',
          cachedBytes: bytes,
        );
        try {
          await widget.repository.saveProjectFigures(_currentProject.id, [persistedFig]);
        } catch (_) {}

        setState(() {
          _attachedFigures.add({
            'id': stableId,
            'figure_id': stableId,
            'name': file.name,
            'mime_type': mediaType,
            'width': imgW,
            'height': imgH,
            'file_size': bytes!.length,
            'storage_key': '${_currentProject.id}/${stableId}_${file.name}',
            'caption': defaultCap,
            'description': 'Visual research material: $titleName ($ext).',
            'alt_text': '$titleName scientific figure',
            'placement': defaultPlacement,
            'placement_priority': 'medium',
            'source_provenance': 'user_upload',
            'approval_status': 'pending',
            'base64': b64,
            'bytes': bytes,
          });
        });
        addedCount++;
      }

      if (addedCount > 0 && mounted) {
        if (_documentMode && _controllers['source_draft']!.text.trim().isEmpty) {
          final addedFigureMaps = _attachedFigures.sublist(_attachedFigures.length - addedCount);
          final buf = StringBuffer();
          for (final fig in addedFigureMaps) {
            if (buf.isNotEmpty) buf.write('\n\n');
            buf.writeln('=== RESEARCH FIGURE: ${fig['name']} ===');
            buf.writeln('Caption: ${fig['caption']}');
            buf.writeln('Marker: ![${fig['caption']}](${fig['id']})');
            buf.writeln('Visual Research Material: Attached empirical figure and experimental evidence representing ${fig['caption']}.');
          }
          setState(() {
            _controllers['source_draft']!.text = buf.toString();
            for (final fig in addedFigureMaps) {
              final b = fig['bytes'];
              final size = b is Uint8List ? b.length : (b is List ? b.length : 0);
              _attachedFiles.add((name: fig['name'] as String, size: size));
            }
            if (_controllers['title']!.text.trim().isEmpty ||
                _controllers['title']!.text.trim() == 'Scientific Research Study') {
              _controllers['title']!.text = addedFigureMaps.first['caption'].toString().replaceFirst(RegExp(r'^Figure \d+:\s*'), '');
            }
          });
        }
        _showMessage('Added $addedCount figure${addedCount == 1 ? '' : 's'} to manuscript.');
      }
    } catch (e) {
      if (mounted) _showMessage('Could not attach figure: $e', isError: true);
    }
  }

  Widget _buildFiguresSection() {
    return Card(
      elevation: 0,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(color: Theme.of(context).colorScheme.outlineVariant),
      ),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(Icons.photo_library_outlined, color: Theme.of(context).colorScheme.primary),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    'Illustrations & Figures',
                    style: Theme.of(context).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.bold),
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
                if (_attachedFigures.isNotEmpty)
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
                    decoration: BoxDecoration(
                      color: Theme.of(context).colorScheme.primary.withValues(alpha: 0.12),
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: Text(
                      '${_attachedFigures.length}',
                      style: TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.bold,
                        color: Theme.of(context).colorScheme.primary,
                      ),
                    ),
                  ),
              ],
            ),
            const SizedBox(height: 6),
            Text(
              'Upload architectural diagrams, benchmark charts, or schematics. The AI will weave references and discuss them directly in the paper.',
              style: Theme.of(context).textTheme.bodySmall,
            ),
            const SizedBox(height: 10),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                FilledButton.tonalIcon(
                  key: const ValueKey('button-upload-figure'),
                  onPressed: _pickFigureImage,
                  icon: const Icon(Icons.add_photo_alternate, size: 16),
                  label: const Text('Add Figure'),
                ),
                if (_attachedFigures.isNotEmpty)
                  OutlinedButton.icon(
                    key: const ValueKey('button-plan-figures'),
                    onPressed: _autoPlanFigurePlacements,
                    icon: const Icon(Icons.alt_route, size: 16),
                    label: const Text('Auto-Plan Placement'),
                  ),
                OutlinedButton.icon(
                  key: const ValueKey('button-restore-figure'),
                  onPressed: _showRestoreFigureDialog,
                  icon: const Icon(Icons.history, size: 16),
                  label: const Text('Restore Saved'),
                ),
              ],
            ),
            if (_attachedFigures.isNotEmpty) ...[
              const SizedBox(height: 14),
              for (var i = 0; i < _attachedFigures.length; i++) ...[
                _buildFigureItemCard(i),
                if (i < _attachedFigures.length - 1) const SizedBox(height: 10),
              ],
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildFigureItemCard(int index) {
    final fig = _attachedFigures[index];
    Uint8List? bytes;
    if (fig['bytes'] is Uint8List) {
      bytes = fig['bytes'] as Uint8List;
    } else if (fig['bytes'] is List) {
      try {
        bytes = Uint8List.fromList((fig['bytes'] as List).map((e) => (e as num).toInt()).toList());
        fig['bytes'] = bytes;
      } catch (e) {
        debugPrint('Failed to decode figure bytes list: $e');
      }
    }
    if (bytes == null && fig['base64'] is String) {
      try {
        final b64 = (fig['base64'] as String).split('base64,').last;
        bytes = base64Decode(b64);
        fig['bytes'] = bytes;
      } catch (e) {
        debugPrint('Failed to decode figure base64 string: $e');
      }
    }

    final thumbnailWidget = ClipRRect(
      borderRadius: BorderRadius.circular(6),
      child: bytes != null
          ? Image.memory(
              bytes,
              width: 48,
              height: 48,
              fit: BoxFit.cover,
            )
          : (fig['storage_key'] is String
              ? FutureBuilder<Uint8List?>(
                  future: widget.repository.getFigureBytes(fig['storage_key'] as String),
                  builder: (context, snapshot) {
                    if (snapshot.hasData && snapshot.data != null) {
                      fig['bytes'] = snapshot.data;
                      return Image.memory(
                        snapshot.data!,
                        width: 48,
                        height: 48,
                        fit: BoxFit.cover,
                      );
                    }
                    return Container(
                      width: 48,
                      height: 48,
                      color: Colors.grey.shade200,
                      child: const Icon(Icons.image, color: Colors.grey),
                    );
                  },
                )
              : Container(
                  width: 48,
                  height: 48,
                  color: Colors.grey.shade200,
                  child: const Icon(Icons.image, color: Colors.grey),
                )),
    );

    final stableId = (fig['figure_id'] ?? fig['id'] ?? 'FIG-${index + 1}').toString();
    final figW = (fig['width'] as num?)?.toInt() ?? 0;
    final figH = (fig['height'] as num?)?.toInt() ?? 0;
    final statusVal = (fig['placement_status'] as String?) ?? 'unplaced';

    final tappableThumb = InkWell(
      onTap: bytes != null
          ? () => _showFullResFigurePreview(
                bytes!,
                (fig['caption'] as String?) ?? (fig['name'] as String?) ?? stableId,
              )
          : null,
      borderRadius: BorderRadius.circular(6),
      child: thumbnailWidget,
    );

    final actionMenu = PopupMenuButton<String>(
      tooltip: 'Figure actions',
      padding: EdgeInsets.zero,
      icon: const Icon(Icons.more_vert, size: 20),
      onSelected: (action) {
        switch (action) {
          case 'preview':
            if (bytes != null) {
              _showFullResFigurePreview(
                bytes,
                (fig['caption'] as String?) ?? (fig['name'] as String?) ?? stableId,
              );
            }
            break;
          case 'up':
            if (index > 0) {
              setState(() {
                final item = _attachedFigures.removeAt(index);
                _attachedFigures.insert(index - 1, item);
              });
            }
            break;
          case 'down':
            if (index < _attachedFigures.length - 1) {
              setState(() {
                final item = _attachedFigures.removeAt(index);
                _attachedFigures.insert(index + 1, item);
              });
            }
            break;
          case 'remove':
            final removed = _attachedFigures.removeAt(index);
            final figId = removed['id'] as String?;
            if (figId != null) {
              widget.repository.deleteProjectFigure(_currentProject.id, figId);
            }
            setState(() {});
            break;
        }
      },
      itemBuilder: (_) => [
        if (bytes != null)
          const PopupMenuItem(
            value: 'preview',
            child: ListTile(
              dense: true,
              leading: Icon(Icons.zoom_in, size: 18),
              title: Text('Preview Full Resolution'),
            ),
          ),
        PopupMenuItem(
          value: 'up',
          enabled: index > 0,
          child: const ListTile(
            dense: true,
            leading: Icon(Icons.arrow_upward, size: 18),
            title: Text('Move Up'),
          ),
        ),
        PopupMenuItem(
          value: 'down',
          enabled: index < _attachedFigures.length - 1,
          child: const ListTile(
            dense: true,
            leading: Icon(Icons.arrow_downward, size: 18),
            title: Text('Move Down'),
          ),
        ),
        const PopupMenuItem(
          value: 'remove',
          child: ListTile(
            dense: true,
            leading: Icon(Icons.delete_outline, size: 18, color: Colors.red),
            title: Text('Remove Figure', style: TextStyle(color: Colors.red)),
          ),
        ),
      ],
    );

    final formFieldsWidget = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        TextFormField(
          initialValue: fig['caption'] as String? ?? '',
          style: const TextStyle(fontSize: 12.5),
          decoration: const InputDecoration(
            labelText: 'Figure Caption',
            isDense: true,
            contentPadding: EdgeInsets.symmetric(horizontal: 10, vertical: 8),
          ),
          onChanged: (val) {
            fig['caption'] = val;
          },
        ),
        const SizedBox(height: 6),
        TextFormField(
          initialValue: fig['description'] as String? ?? '',
          style: const TextStyle(fontSize: 12.5),
          decoration: const InputDecoration(
            labelText: 'Key Takeaways / Semantic Description (for AI)',
            hintText: 'e.g. Highlights the convergence speedup...',
            isDense: true,
            contentPadding: EdgeInsets.symmetric(horizontal: 10, vertical: 8),
          ),
          onChanged: (val) {
            fig['description'] = val;
          },
        ),
        const SizedBox(height: 6),
        TextFormField(
          initialValue: fig['alt_text'] as String? ?? '',
          style: const TextStyle(fontSize: 12.5),
          decoration: const InputDecoration(
            labelText: 'Accessibility Alt Text',
            hintText: 'Describe visual elements for screen readers',
            isDense: true,
            contentPadding: EdgeInsets.symmetric(horizontal: 10, vertical: 8),
          ),
          onChanged: (val) {
            fig['alt_text'] = val;
          },
        ),
        const SizedBox(height: 6),
        TextFormField(
          initialValue: fig['target_anchor'] as String? ?? '',
          style: const TextStyle(fontSize: 12),
          decoration: const InputDecoration(
            labelText: 'Placement Anchor (optional)',
            hintText: 'e.g. After methodology architecture explanation',
            isDense: true,
            contentPadding: EdgeInsets.symmetric(horizontal: 10, vertical: 8),
          ),
          onChanged: (val) {
            fig['target_anchor'] = val;
          },
        ),
        const SizedBox(height: 8),
        Wrap(
          spacing: 10,
          runSpacing: 6,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 220),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    'Section: ',
                    style: Theme.of(context).textTheme.bodySmall?.copyWith(fontSize: 11),
                  ),
                  const SizedBox(width: 4),
                  Flexible(
                    child: DropdownButton<String>(
                      value: _requestedSections.contains(fig['section_id'])
                          ? fig['section_id'] as String
                          : 'auto',
                      isDense: true,
                      isExpanded: true,
                      style: Theme.of(context).textTheme.bodySmall?.copyWith(fontSize: 11.5),
                      items: [
                        const DropdownMenuItem(
                          value: 'auto',
                          child: Text('Auto (AI planned)', overflow: TextOverflow.ellipsis),
                        ),
                        for (final s in _requestedSections)
                          DropdownMenuItem(
                            value: s,
                            child: Text(s.replaceAll('_', ' '), overflow: TextOverflow.ellipsis),
                          ),
                      ],
                      onChanged: (val) {
                        setState(() {
                          fig['section_id'] = val == 'auto' ? null : val;
                        });
                      },
                    ),
                  ),
                ],
              ),
            ),
            ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 220),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    'Width: ',
                    style: Theme.of(context).textTheme.bodySmall?.copyWith(fontSize: 11),
                  ),
                  const SizedBox(width: 4),
                  Flexible(
                    child: DropdownButton<String>(
                      value: fig['placement'] as String? ?? 'column_width',
                      isDense: true,
                      isExpanded: true,
                      style: Theme.of(context).textTheme.bodySmall?.copyWith(fontSize: 11.5),
                      items: const [
                        DropdownMenuItem(
                          value: 'column_width',
                          child: Text('Column Width', overflow: TextOverflow.ellipsis),
                        ),
                        DropdownMenuItem(
                          value: 'full_width',
                          child: Text('Full Page Width', overflow: TextOverflow.ellipsis),
                        ),
                      ],
                      onChanged: (val) {
                        if (val != null) {
                          setState(() {
                            fig['placement'] = val;
                          });
                        }
                      },
                    ),
                  ),
                ],
              ),
            ),
            ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 160),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    'Priority: ',
                    style: Theme.of(context).textTheme.bodySmall?.copyWith(fontSize: 11),
                  ),
                  const SizedBox(width: 4),
                  Flexible(
                    child: DropdownButton<String>(
                      value: const {'high', 'medium', 'low'}.contains(fig['placement_priority'])
                          ? fig['placement_priority'] as String
                          : 'medium',
                      isDense: true,
                      isExpanded: true,
                      style: Theme.of(context).textTheme.bodySmall?.copyWith(fontSize: 11.5),
                      items: const [
                        DropdownMenuItem(value: 'high', child: Text('High')),
                        DropdownMenuItem(value: 'medium', child: Text('Medium')),
                        DropdownMenuItem(value: 'low', child: Text('Low')),
                      ],
                      onChanged: (val) {
                        if (val != null) {
                          setState(() {
                            fig['placement_priority'] = val;
                          });
                        }
                      },
                    ),
                  ),
                ],
              ),
            ),
            FilterChip(
              visualDensity: VisualDensity.compact,
              label: Text(
                statusVal == 'approved'
                    ? 'Placement Approved'
                    : (statusVal == 'rejected' ? 'Plan Rejected' : 'Review Plan'),
                style: TextStyle(
                  fontSize: 10.5,
                  color: statusVal == 'approved'
                      ? Colors.green.shade900
                      : (statusVal == 'rejected' ? Colors.red.shade900 : Colors.blue.shade900),
                  fontWeight: FontWeight.w600,
                ),
              ),
              selected: statusVal == 'approved',
              selectedColor: Colors.green.shade100,
              backgroundColor: statusVal == 'rejected' ? Colors.red.shade50 : Colors.blue.shade50,
              checkmarkColor: Colors.green.shade900,
              onSelected: (selected) {
                setState(() {
                  fig['placement_status'] = selected ? 'approved' : 'assigned';
                  fig['approval_status'] = selected ? 'approved' : 'pending';
                });
              },
            ),
          ],
        ),
      ],
    );

    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: Theme.of(context).colorScheme.surface,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: Theme.of(context).colorScheme.outlineVariant),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              tappableThumb,
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Fig. ${index + 1}: ${fig['name'] ?? 'Research Figure'}',
                      style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 13),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                    const SizedBox(height: 2),
                    Wrap(
                      spacing: 6,
                      runSpacing: 4,
                      children: [
                        Text(
                          stableId,
                          style: TextStyle(
                            fontSize: 10.5,
                            fontFamily: 'monospace',
                            color: Theme.of(context).colorScheme.primary,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                        if (figW > 0 && figH > 0)
                          Text(
                            '${figW}x$figH px',
                            style: Theme.of(context).textTheme.bodySmall?.copyWith(fontSize: 10.5),
                          ),
                        if (bytes != null)
                          Text(
                            'Asset ready',
                            style: TextStyle(fontSize: 10.5, color: Colors.green.shade800),
                          ),
                      ],
                    ),
                  ],
                ),
              ),
              actionMenu,
            ],
          ),
          const SizedBox(height: 10),
          formFieldsWidget,
        ],
      ),
    );
  }

  void _showFullResFigurePreview(Uint8List bytes, String title) {
    showDialog<void>(
      context: context,
      builder: (dlgCtx) => Dialog(
        insetPadding: const EdgeInsets.all(16),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 8, 8),
              child: Row(
                children: [
                  Expanded(
                    child: Text(
                      title,
                      style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 14),
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ),
                  IconButton(
                    icon: const Icon(Icons.close),
                    onPressed: () => Navigator.pop(dlgCtx),
                  ),
                ],
              ),
            ),
            const Divider(height: 1),
            ConstrainedBox(
              constraints: const BoxConstraints(maxHeight: 480, maxWidth: 640),
              child: InteractiveViewer(
                minScale: 0.5,
                maxScale: 4.0,
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Image.memory(bytes, fit: BoxFit.contain),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _showRestoreFigureDialog() async {
    final savedFigs = await widget.repository.listReusableFiguresAcrossProjects(
      excludeProjectId: _currentProject.id,
    );
    if (!mounted) return;
    if (savedFigs.isEmpty) {
      _showMessage('No saved figures found in other projects to restore.');
      return;
    }
    final chosen = await showDialog<ProjectFigure>(
      context: context,
      builder: (dlgCtx) => AlertDialog(
        title: const Text('Restore Figure from Saved Project'),
        content: SizedBox(
          width: 420,
          child: ListView.separated(
            shrinkWrap: true,
            itemCount: savedFigs.length,
            separatorBuilder: (_, __) => const Divider(height: 1),
            itemBuilder: (_, idx) {
              final sf = savedFigs[idx];
              return ListTile(
                leading: sf.cachedBytes != null
                    ? Image.memory(sf.cachedBytes!, width: 44, height: 44, fit: BoxFit.cover)
                    : const Icon(Icons.image),
                title: Text(sf.filename, maxLines: 1, overflow: TextOverflow.ellipsis),
                subtitle: Text(
                  '${sf.figureId} • ${sf.caption}',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
                onTap: () => Navigator.pop(dlgCtx, sf),
              );
            },
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(dlgCtx), child: const Text('Cancel')),
        ],
      ),
    );
    if (chosen == null || !mounted || chosen.cachedBytes == null) return;
    final stableId = ProjectFigure.generateStableFigureId();
    final bytes = chosen.cachedBytes!;
    final restored = ProjectFigure(
      id: stableId,
      figureId: stableId,
      assetId: chosen.assetId,
      projectId: _currentProject.id,
      figureNumber: _nextFigureNumber(),
      filename: chosen.filename,
      mimeType: chosen.mimeType,
      width: chosen.width,
      height: chosen.height,
      fileSize: bytes.length,
      caption: chosen.caption,
      altText: chosen.altText,
      placement: chosen.placement,
      sourceProvenance: 'restored_project',
      storageKey: '',
      cachedBytes: bytes,
    );
    await widget.repository.saveProjectFigures(_currentProject.id, [restored]);
    if (!mounted) return;
    setState(() {
      _attachedFigures.add({
        'id': stableId,
        'figure_id': stableId,
        'name': chosen.filename,
        'mime_type': chosen.mimeType,
        'width': chosen.width,
        'height': chosen.height,
        'file_size': bytes.length,
        'caption': chosen.caption,
        'description': chosen.altText.isNotEmpty ? chosen.altText : chosen.caption,
        'alt_text': chosen.altText,
        'placement': chosen.placement.value,
        'source_provenance': 'restored_project',
        'base64': ProjectFigure.formatDataUri(chosen.mimeType, bytes),
        'bytes': bytes,
      });
    });
    _showMessage('Restored "${chosen.filename}" ($stableId) into current project.');
  }

  Future<void> _autoPlanFigurePlacements() async {
    if (_attachedFigures.isEmpty) {
      _showMessage('No figures attached to plan.', isError: true);
      return;
    }
    final sections = _requestedSections;
    final methodSec = sections.firstWhere(
      (s) => s.contains('method') || s.contains('system') || s.contains('approach'),
      orElse: () => sections.isNotEmpty ? sections.first : 'methodology',
    );
    final resultsSec = sections.firstWhere(
      (s) => s.contains('result') || s.contains('eval') || s.contains('experiment'),
      orElse: () => sections.isNotEmpty ? sections.last : 'results',
    );

    final sep = _documentTemplate == 'ieeetran_research_article' ? ':' : '.';
    final proposed = <Map<String, dynamic>>[];

    for (var i = 0; i < _attachedFigures.length; i++) {
      final fig = _attachedFigures[i];
      final name = (fig['name'] as String? ?? '').toLowerCase();
      final caption = (fig['caption'] as String? ?? '').toLowerCase();
      final desc = (fig['description'] as String? ?? '').toLowerCase();
      final combined = '$name $caption $desc';
      final w = (fig['width'] as num?)?.toInt() ?? 0;
      final h = (fig['height'] as num?)?.toInt() ?? 0;
      final aspect = (w > 0 && h > 0) ? (w / h) : 1.0;

      String category;
      String targetSec;
      String placement;
      String anchor;
      String priority;
      double confidence;

      if (combined.contains('flowchart') || combined.contains('pipeline') || combined.contains('workflow') || combined.contains('overview')) {
        category = 'flowchart';
        targetSec = methodSec;
        placement = aspect >= 1.75 ? 'full_width' : 'column_width';
        anchor = 'After methodology workflow overview paragraph';
        priority = 'high';
        confidence = 0.88;
      } else if (combined.contains('arch') || combined.contains('model') || combined.contains('topology') || combined.contains('decoder') || combined.contains('network')) {
        category = 'architecture_diagram';
        targetSec = methodSec;
        placement = 'full_width';
        anchor = 'After system architecture introduction';
        priority = 'high';
        confidence = 0.90;
      } else if (combined.contains('graph') || combined.contains('chart') || combined.contains('curve') || combined.contains('roc') || combined.contains('loss') || combined.contains('convergence') || combined.contains('speedup')) {
        category = 'graph';
        targetSec = resultsSec;
        placement = aspect >= 1.85 ? 'full_width' : 'column_width';
        anchor = 'After quantitative comparison paragraph';
        priority = 'high';
        confidence = 0.86;
      } else if (combined.contains('screen') || combined.contains('ui') || combined.contains('interface') || combined.contains('dashboard') || combined.contains('app')) {
        category = 'screenshot';
        targetSec = resultsSec;
        placement = 'column_width';
        anchor = 'After implementation walkthrough paragraph';
        priority = 'medium';
        confidence = 0.84;
      } else if (combined.contains('result') || combined.contains('eval') || combined.contains('exp') || combined.contains('ablation') || combined.contains('benchmark')) {
        category = 'experimental_result';
        targetSec = resultsSec;
        placement = aspect >= 1.85 ? 'full_width' : 'column_width';
        anchor = 'After empirical evaluation findings';
        priority = 'high';
        confidence = 0.85;
      } else {
        category = 'other';
        targetSec = (i % 2 == 0) ? methodSec : resultsSec;
        placement = aspect >= 1.85 ? 'full_width' : 'column_width';
        anchor = 'After primary ${targetSec.replaceAll('_', ' ')} explanation';
        priority = 'medium';
        confidence = 0.65;
      }

      final rawCap = fig['caption'] as String? ?? '';
      final cleanCap = rawCap.replaceFirst(RegExp(r'^(?:Figure|Fig\.?)\s*\d+[\s.:\-–—]*', caseSensitive: false), '').trim();
      final finalCap = cleanCap.isNotEmpty ? cleanCap : (fig['name'] as String? ?? 'Research Material');

      proposed.add({
        'index': i,
        'id': (fig['figure_id'] ?? fig['id'] ?? 'FIG-${i + 1}').toString(),
        'category': category,
        'section_id': targetSec,
        'target_anchor': anchor,
        'placement': placement,
        'placement_priority': priority,
        'confidence': confidence,
        'caption': 'Fig. ${i + 1}$sep $finalCap',
        'rationale': 'Semantic mapping: classified as $category for ${targetSec.replaceAll('_', ' ')} ($anchor).',
        'approved': true,
      });
    }

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dlgCtx) => StatefulBuilder(
        builder: (ctx, setDlgState) => AlertDialog(
          title: const Text('Review Figure Placement Plan'),
          content: SizedBox(
            width: 480,
            child: SingleChildScrollView(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  for (final item in proposed) ...[
                    Container(
                      margin: const EdgeInsets.only(bottom: 10),
                      padding: const EdgeInsets.all(10),
                      decoration: BoxDecoration(
                        borderRadius: BorderRadius.circular(8),
                        border: Border.all(color: Theme.of(ctx).colorScheme.outlineVariant),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Expanded(
                                child: Text(
                                  '${item['id']} • ${item['caption']}',
                                  style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 12.5),
                                  maxLines: 2,
                                  overflow: TextOverflow.ellipsis,
                                ),
                              ),
                              Switch(
                                value: item['approved'] == true,
                                onChanged: (val) => setDlgState(() => item['approved'] = val),
                              ),
                            ],
                          ),
                          Text(
                            'Section: ${(item['section_id'] as String).replaceAll('_', ' ')} | Width: ${item['placement'] == 'full_width' ? 'Two-Column Span' : 'Single Column'} | Priority: ${item['placement_priority']}',
                            style: const TextStyle(fontSize: 11),
                          ),
                          Text(
                            'Anchor: ${item['target_anchor']}',
                            style: const TextStyle(fontSize: 11),
                          ),
                          Text(
                            'Confidence: ${((item['confidence'] as double) * 100).round()}% — ${item['rationale']}',
                            style: Theme.of(ctx).textTheme.bodySmall?.copyWith(fontSize: 10.5),
                          ),
                        ],
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(dlgCtx, false), child: const Text('Cancel')),
            FilledButton(
              onPressed: () => Navigator.pop(dlgCtx, true),
              child: const Text('Apply Reviewed Plan'),
            ),
          ],
        ),
      ),
    );

    if (confirmed != true || !mounted) return;
    setState(() {
      for (final item in proposed) {
        final idx = item['index'] as int;
        final fig = _attachedFigures[idx];
        final approved = item['approved'] == true;
        fig['category'] = item['category'];
        fig['section_id'] = item['section_id'];
        fig['target_anchor'] = item['target_anchor'];
        fig['placement'] = item['placement'];
        fig['placement_priority'] = item['placement_priority'];
        fig['analysis_confidence'] = item['confidence'];
        fig['rationale'] = item['rationale'];
        fig['caption'] = item['caption'];
        fig['placement_status'] = approved ? 'approved' : 'rejected';
        fig['approval_status'] = approved ? 'approved' : 'rejected';
      }
    });

    _showMessage('Applied reviewed placement plan for ${_attachedFigures.length} figures.');
  }

  Widget _buildAuthorsAndAffiliationsSection() {
    if (_documentTemplate != 'ieee_conference' &&
        _documentTemplate != 'ieeetran_research_article' &&
        _authors.isEmpty &&
        _affiliations.isEmpty) {
      return const SizedBox.shrink();
    }
    final report = AuthorAffiliationValidator.validate(
      authors: _authors,
      affiliations: _affiliations,
    );

    return ResbudAuthorSection(
      authors: _authors,
      affiliations: _affiliations,
      validationReport: report,
      onAddAuthor: () => _showAddAuthorDialog(),
      onAddAffiliation: () => _showAddAffiliationDialog(),
      onEditAuthor: (index) => _showAddAuthorDialog(existing: _authors[index], index: index),
      onEditAffiliation: (index) => _showAddAffiliationDialog(existing: _affiliations[index], index: index),
      onMoveAuthor: _moveAuthor,
      onRemoveAuthor: (index) {
        setState(() {
          _authors.removeAt(index);
          for (var i = 0; i < _authors.length; i++) {
            _authors[i] = _authors[i].copyWith(order: i + 1);
          }
        });
      },
      onRemoveAffiliation: (index) {
        setState(() {
          final removed = _affiliations.removeAt(index);
          for (var a = 0; a < _authors.length; a++) {
            final auth = _authors[a];
            if (auth.affiliationIds.contains(removed.id)) {
              final updatedIds = auth.affiliationIds.where((id) => id != removed.id).toList();
              _authors[a] = auth.copyWith(affiliationIds: updatedIds);
            }
          }
        });
      },
      onPrefillAuthors: _prefillSampleIeeeAuthors,
    );
  }

  void _moveAuthor(int index, int delta) {
    final targetIndex = index + delta;
    if (targetIndex < 0 || targetIndex >= _authors.length) return;
    setState(() {
      final moved = _authors.removeAt(index);
      _authors.insert(targetIndex, moved);
      for (var i = 0; i < _authors.length; i++) {
        _authors[i] = _authors[i].copyWith(order: i + 1);
      }
    });
  }

  void _prefillSampleIeeeAuthors() {
    setState(() {
      _affiliations.clear();
      _affiliations.addAll([
        const AuthorAffiliationPayload(
          id: 'aff_1',
          department: 'Department of Computer Science & Engineering',
          institution: 'National Institute of Technology',
          city: 'Rourkela',
          state: 'Odisha',
          country: 'India',
        ),
        const AuthorAffiliationPayload(
          id: 'aff_2',
          department: 'Department of Biomedical Engineering',
          institution: 'School of Healthcare Sciences',
          city: 'Bhubaneswar',
          state: 'Odisha',
          country: 'India',
        ),
      ]);

      _authors.clear();
      _authors.addAll([
        const AuthorMetadataPayload(
          id: 'auth_1',
          name: 'Dr. Aris Thorne',
          order: 1,
          affiliationIds: ['aff_1'],
          email: 'aris.thorne@nitrkl.ac.in',
          orcid: '0000-0002-1825-0097',
          roleOrTitle: 'Senior Member, IEEE',
          isCorresponding: true,
        ),
        const AuthorMetadataPayload(
          id: 'auth_2',
          name: 'Elena Vance',
          order: 2,
          affiliationIds: ['aff_1'],
          email: 'elena.vance@nitrkl.ac.in',
          orcid: '0000-0001-5234-8890',
          roleOrTitle: 'Graduate Student Member, IEEE',
        ),
        const AuthorMetadataPayload(
          id: 'auth_3',
          name: 'Marcus Zhao',
          order: 3,
          affiliationIds: ['aff_2'],
          email: 'marcus.zhao@shs.ac.in',
          roleOrTitle: 'Member, IEEE',
        ),
        const AuthorMetadataPayload(
          id: 'auth_4',
          name: 'Dr. Clara Oswald',
          order: 4,
          affiliationIds: ['aff_1', 'aff_2'],
          email: 'clara.oswald@nitrkl.ac.in',
          roleOrTitle: 'Associate Professor',
        ),
        const AuthorMetadataPayload(
          id: 'auth_5',
          name: 'Robert Song',
          order: 5,
          affiliationIds: ['aff_2'],
          email: 'robert.song@shs.ac.in',
          roleOrTitle: 'Research Scholar',
        ),
      ]);
    });
    _showMessage('Loaded example IEEE author configuration.');
  }

  Future<AuthorAffiliationPayload?> _showAddAffiliationDialog({
    AuthorAffiliationPayload? existing,
    int? index,
  }) async {
    final nextNum = _affiliations.length + 1;
    final idController = TextEditingController(text: existing?.id ?? 'aff_$nextNum');
    final instController = TextEditingController(text: existing?.institution ?? '');
    final deptController = TextEditingController(text: existing?.department ?? '');
    final cityController = TextEditingController(text: existing?.city ?? '');
    final stateController = TextEditingController(text: existing?.state ?? '');
    final countryController = TextEditingController(text: existing?.country ?? '');

    final saved = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(existing != null ? 'Edit Institutional Affiliation' : 'Add Institutional Affiliation'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: instController,
                decoration: const InputDecoration(
                  labelText: 'Institution / University *',
                  hintText: 'e.g. Stanford University',
                ),
              ),
              const SizedBox(height: 8),
              TextField(
                controller: deptController,
                decoration: const InputDecoration(
                  labelText: 'Department',
                  hintText: 'e.g. Dept. of Computer Science',
                ),
              ),
              const SizedBox(height: 8),
              TextField(
                controller: cityController,
                decoration: const InputDecoration(
                  labelText: 'City',
                  hintText: 'e.g. Stanford',
                ),
              ),
              const SizedBox(height: 8),
              TextField(
                controller: stateController,
                decoration: const InputDecoration(
                  labelText: 'State / Region',
                  hintText: 'e.g. CA',
                ),
              ),
              const SizedBox(height: 8),
              TextField(
                controller: countryController,
                decoration: const InputDecoration(
                  labelText: 'Country',
                  hintText: 'e.g. USA',
                ),
              ),
              const SizedBox(height: 8),
              TextField(
                controller: idController,
                decoration: const InputDecoration(
                  labelText: 'Affiliation ID *',
                  hintText: 'aff_1',
                ),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
          FilledButton(
            onPressed: () {
              if (instController.text.trim().isEmpty) return;
              Navigator.pop(context, true);
            },
            child: Text(existing != null ? 'Save Changes' : 'Add Affiliation'),
          ),
        ],
      ),
    );

    if (saved == true && instController.text.trim().isNotEmpty) {
      final cleanId = idController.text.trim().isNotEmpty ? idController.text.trim() : 'aff_${_affiliations.length + 1}';
      final newAff = AuthorAffiliationPayload(
        id: cleanId,
        institution: instController.text.trim(),
        department: deptController.text.trim().isNotEmpty ? deptController.text.trim() : null,
        city: cityController.text.trim().isNotEmpty ? cityController.text.trim() : null,
        state: stateController.text.trim().isNotEmpty ? stateController.text.trim() : null,
        country: countryController.text.trim().isNotEmpty ? countryController.text.trim() : null,
      );

      setState(() {
        if (existing != null && index != null) {
          final oldId = existing.id;
          _affiliations[index] = newAff;
          if (oldId != cleanId) {
            for (var a = 0; a < _authors.length; a++) {
              final auth = _authors[a];
              if (auth.affiliationIds.contains(oldId)) {
                final updated = auth.affiliationIds.map((id) => id == oldId ? cleanId : id).toList();
                _authors[a] = auth.copyWith(affiliationIds: updated);
              }
            }
          }
        } else {
          _affiliations.add(newAff);
        }
      });
      return newAff;
    }
    return null;
  }

  Future<void> _showAddAuthorDialog({AuthorMetadataPayload? existing, int? index}) async {
    final nameController = TextEditingController(text: existing?.name ?? '');
    final emailController = TextEditingController(text: existing?.email ?? '');
    final roleController = TextEditingController(text: existing?.roleOrTitle ?? '');
    final orcidController = TextEditingController(text: existing?.orcid ?? '');
    final fundingController = TextEditingController(text: existing?.fundingAcknowledgment ?? '');
    final footnoteController = TextEditingController(text: existing?.authorFootnote ?? '');
    final selectedAffils = Set<String>.from(existing?.affiliationIds ?? []);
    bool isCorresponding = existing?.isCorresponding ?? false;

    final saved = await showDialog<bool>(
      context: context,
      builder: (context) => StatefulBuilder(
        builder: (context, setDlgState) => AlertDialog(
          title: Text(existing != null ? 'Edit Author' : 'Add Author'),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                TextField(
                  controller: nameController,
                  decoration: const InputDecoration(labelText: 'Full Name *', hintText: 'e.g. Dr. Jane Doe'),
                ),
                const SizedBox(height: 8),
                TextField(
                  controller: emailController,
                  decoration: const InputDecoration(labelText: 'Email Address (Optional)', hintText: 'jane.doe@university.edu'),
                ),
                const SizedBox(height: 8),
                TextField(
                  controller: roleController,
                  decoration: const InputDecoration(labelText: 'Role / Academic Title (Optional)', hintText: 'e.g. Member, IEEE'),
                ),
                const SizedBox(height: 8),
                TextField(
                  controller: orcidController,
                  decoration: const InputDecoration(
                    labelText: 'ORCID (Optional)',
                    hintText: '0000-0002-1825-0097',
                  ),
                ),
                const SizedBox(height: 12),
                Row(
                  children: [
                    const Expanded(
                      child: Text('Assign Institutional Affiliations:', style: TextStyle(fontWeight: FontWeight.w600, fontSize: 12)),
                    ),
                    TextButton.icon(
                      style: TextButton.styleFrom(visualDensity: VisualDensity.compact),
                      icon: const Icon(Icons.add, size: 14),
                      label: const Text('New', style: TextStyle(fontSize: 11)),
                      onPressed: () async {
                        final created = await _showAddAffiliationDialog();
                        if (created != null) {
                          setDlgState(() {
                            selectedAffils.add(created.id);
                          });
                        }
                      },
                    ),
                  ],
                ),
                const SizedBox(height: 4),
                if (_affiliations.isEmpty)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 4),
                    child: Text(
                      'No affiliations available yet. Tap "+ New" above to create one.',
                      style: TextStyle(fontSize: 11, fontStyle: FontStyle.italic, color: Theme.of(context).colorScheme.outline),
                    ),
                  )
                else
                  for (var affIdx = 0; affIdx < _affiliations.length; affIdx++) ...[
                    CheckboxListTile(
                      dense: true,
                      contentPadding: EdgeInsets.zero,
                      title: Text(
                        '[${affIdx + 1}] ${_affiliations[affIdx].institution}',
                        style: const TextStyle(fontSize: 12),
                        overflow: TextOverflow.ellipsis,
                      ),
                      subtitle: _affiliations[affIdx].department != null
                          ? Text(_affiliations[affIdx].department!, style: const TextStyle(fontSize: 10.5))
                          : null,
                      value: selectedAffils.contains(_affiliations[affIdx].id),
                      onChanged: (checked) {
                        setDlgState(() {
                          if (checked == true) {
                            selectedAffils.add(_affiliations[affIdx].id);
                          } else {
                            selectedAffils.remove(_affiliations[affIdx].id);
                          }
                        });
                      },
                    ),
                  ],
                const SizedBox(height: 8),
                SwitchListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Corresponding Author (*)', style: TextStyle(fontSize: 13)),
                  value: isCorresponding,
                  onChanged: (val) => setDlgState(() => isCorresponding = val),
                ),
                const SizedBox(height: 8),
                TextField(
                  controller: fundingController,
                  decoration: const InputDecoration(
                    labelText: 'Funding Acknowledgment (Optional)',
                    hintText: 'Supported by Grant #...',
                  ),
                ),
                const SizedBox(height: 8),
                TextField(
                  controller: footnoteController,
                  decoration: const InputDecoration(
                    labelText: 'Author Footnote (Optional)',
                    hintText: 'e.g. Work done while at ... or Equal contribution.',
                  ),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
            FilledButton(
              onPressed: () {
                if (nameController.text.trim().isEmpty) return;
                Navigator.pop(context, true);
              },
              child: Text(existing != null ? 'Save Changes' : 'Add Author'),
            ),
          ],
        ),
      ),
    );

    if (saved == true && nameController.text.trim().isNotEmpty) {
      final orderVal = existing?.order ?? (_authors.length + 1);
      final authorPayload = AuthorMetadataPayload(
        id: existing?.id,
        name: nameController.text.trim(),
        order: orderVal,
        affiliationIds: selectedAffils.toList(),
        email: emailController.text.trim().isNotEmpty ? emailController.text.trim() : null,
        orcid: orcidController.text.trim().isNotEmpty ? orcidController.text.trim() : null,
        roleOrTitle: roleController.text.trim().isNotEmpty ? roleController.text.trim() : null,
        isCorresponding: isCorresponding,
        fundingAcknowledgment: fundingController.text.trim().isNotEmpty ? fundingController.text.trim() : null,
        authorFootnote: footnoteController.text.trim().isNotEmpty ? footnoteController.text.trim() : null,
      );

      setState(() {
        if (existing != null && index != null) {
          _authors[index] = authorPayload;
        } else {
          _authors.add(authorPayload);
        }
        for (var i = 0; i < _authors.length; i++) {
          _authors[i] = _authors[i].copyWith(order: i + 1);
        }
      });
    }
  }

  Widget _buildManuscriptDepthSelector() {
    final depths = [
      (
        id: 'short',
        title: 'Short',
        scope: '~1,500 words',
        targetWords: 1500,
        description: 'Concise scientific communication focusing on the primary problem, core methodology, and immediate takeaways.',
      ),
      (
        id: 'standard',
        title: 'Standard',
        scope: '~3,000 words',
        targetWords: 3000,
        description: 'Standard academic paper length. Balanced distribution across literature context, methodology, results, and discussion.',
      ),
      (
        id: 'detailed',
        title: 'Detailed',
        scope: '~5,000 words',
        targetWords: 5000,
        description: 'Full peer-reviewed conference depth (NeurIPS, ICML). Formal technical architecture, multi-paragraph validation, and extensive analysis.',
      ),
      (
        id: 'extended',
        title: 'Extended',
        scope: '~7,000 words',
        targetWords: 7000,
        description: 'Exhaustive journal article depth. Deep theoretical foundations, thorough methodology, comprehensive ablation benchmarks, and complete limitations.',
      ),
    ];

    final isCustom = !depths.any((d) => d.targetWords == _targetWordCount);

    return Card(
      elevation: 0,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(color: Theme.of(context).colorScheme.outlineVariant),
      ),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Manuscript Depth & Length Target',
              style: Theme.of(context).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 4),
            Text(
              'Select the target academic scope. The AI adapts section budgets and paragraph depth accordingly.',
              style: Theme.of(context).textTheme.bodySmall,
            ),
            const SizedBox(height: 8),
            Container(
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: Theme.of(context).colorScheme.surfaceContainerHighest.withValues(alpha: 0.5),
                borderRadius: BorderRadius.circular(8),
                border: Border.all(color: Theme.of(context).colorScheme.outlineVariant.withValues(alpha: 0.5)),
              ),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Icon(Icons.info_outline, size: 16, color: Theme.of(context).colorScheme.primary),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      'Target word count covers manuscript body text and abstract. References, tables, figures, captions, and supplementary materials are excluded from this limit.',
                      style: Theme.of(context).textTheme.bodySmall?.copyWith(fontSize: 11.5),
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 12),
            for (final depth in depths) ...[
              InkWell(
                borderRadius: BorderRadius.circular(8),
                onTap: () {
                  setState(() {
                    _targetWordCount = depth.targetWords;
                  });
                },
                child: Container(
                  margin: const EdgeInsets.only(bottom: 8),
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    borderRadius: BorderRadius.circular(8),
                    border: Border.all(
                      color: (_targetWordCount == depth.targetWords)
                          ? Theme.of(context).colorScheme.primary
                          : Theme.of(context).colorScheme.outlineVariant,
                      width: (_targetWordCount == depth.targetWords) ? 1.5 : 1.0,
                    ),
                    color: (_targetWordCount == depth.targetWords)
                        ? Theme.of(context).colorScheme.primaryContainer.withValues(alpha: 0.18)
                        : Theme.of(context).colorScheme.surface,
                  ),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Padding(
                        padding: const EdgeInsets.only(top: 2, right: 8),
                        child: Icon(
                          (_targetWordCount == depth.targetWords)
                              ? Icons.radio_button_checked
                              : Icons.radio_button_unchecked,
                          size: 20,
                          color: (_targetWordCount == depth.targetWords)
                              ? Theme.of(context).colorScheme.primary
                              : Colors.grey.shade500,
                        ),
                      ),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(
                              children: [
                                Expanded(
                                  child: Text(
                                    depth.title,
                                    style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 13),
                                    overflow: TextOverflow.ellipsis,
                                  ),
                                ),
                                const SizedBox(width: 8),
                                Container(
                                  padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                                  decoration: BoxDecoration(
                                    color: Theme.of(context).colorScheme.secondaryContainer.withValues(alpha: 0.5),
                                    borderRadius: BorderRadius.circular(4),
                                  ),
                                  child: Text(
                                    depth.scope,
                                    style: TextStyle(
                                      fontSize: 11,
                                      fontWeight: FontWeight.w600,
                                      color: Theme.of(context).colorScheme.onSecondaryContainer,
                                    ),
                                  ),
                                ),
                              ],
                            ),
                            const SizedBox(height: 4),
                            Text(
                              depth.description,
                              style: Theme.of(context).textTheme.bodySmall?.copyWith(fontSize: 11.5),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ],
            // Custom Word Target Option
            InkWell(
              borderRadius: BorderRadius.circular(8),
              onTap: () {
                if (!isCustom) {
                  setState(() => _targetWordCount = 4000);
                }
              },
              child: Container(
                margin: const EdgeInsets.only(bottom: 8),
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(
                    color: isCustom
                        ? Theme.of(context).colorScheme.primary
                        : Theme.of(context).colorScheme.outlineVariant,
                    width: isCustom ? 1.5 : 1.0,
                  ),
                  color: isCustom
                      ? Theme.of(context).colorScheme.primaryContainer.withValues(alpha: 0.18)
                      : Theme.of(context).colorScheme.surface,
                ),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Padding(
                      padding: const EdgeInsets.only(top: 2, right: 8),
                      child: Icon(
                        isCustom ? Icons.radio_button_checked : Icons.radio_button_unchecked,
                        size: 20,
                        color: isCustom
                            ? Theme.of(context).colorScheme.primary
                            : Colors.grey.shade500,
                      ),
                    ),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              const Expanded(
                                child: Text(
                                  'Custom',
                                  style: TextStyle(fontWeight: FontWeight.bold, fontSize: 13),
                                  overflow: TextOverflow.ellipsis,
                                ),
                              ),
                              const SizedBox(width: 8),
                              Container(
                                padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                                decoration: BoxDecoration(
                                  color: Theme.of(context).colorScheme.secondaryContainer.withValues(alpha: 0.5),
                                  borderRadius: BorderRadius.circular(4),
                                ),
                                child: Text(
                                  '$_targetWordCount words',
                                  style: TextStyle(
                                    fontSize: 11,
                                    fontWeight: FontWeight.w600,
                                    color: Theme.of(context).colorScheme.onSecondaryContainer,
                                  ),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 4),
                          Text(
                            'Specify any exact target length within configured boundaries (500 to 8,000 words).',
                            style: Theme.of(context).textTheme.bodySmall?.copyWith(fontSize: 11.5),
                          ),
                          if (isCustom) ...[
                            const SizedBox(height: 8),
                            Slider(
                              value: _targetWordCount.toDouble().clamp(500, 8000),
                              min: 500,
                              max: 8000,
                              divisions: 15,
                              label: '$_targetWordCount words',
                              onChanged: (value) => setState(() => _targetWordCount = value.round()),
                            ),
                          ],
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 12),
            DropdownButtonFormField<String>(
              key: const ValueKey('citation-style-selector'),
              initialValue: _citationStyle,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'Citation style'),
              items: const [
                DropdownMenuItem(value: 'user_supplied', child: Text('Authoritative user citations', overflow: TextOverflow.ellipsis)),
                DropdownMenuItem(value: 'ieee', child: Text('IEEE style [1]', overflow: TextOverflow.ellipsis)),
                DropdownMenuItem(value: 'apa_7', child: Text('APA 7th edition', overflow: TextOverflow.ellipsis)),
              ],
              onChanged: (val) {
                if (val != null) setState(() => _citationStyle = val);
              },
            ),
            const SizedBox(height: 12),
            DropdownButtonFormField<String>(
              key: const ValueKey('template-selector'),
              initialValue: _documentTemplate,
              isExpanded: true,
              decoration: const InputDecoration(
                labelText: 'Publication format / template',
                prefixIcon: Icon(Icons.article_outlined),
              ),
              items: const [
                DropdownMenuItem(
                  value: 'default',
                  child: Text('Default Manuscript (Standard Academic)', overflow: TextOverflow.ellipsis),
                ),
                DropdownMenuItem(
                  value: 'ieee_conference',
                  child: Text('IEEE Conference Paper', overflow: TextOverflow.ellipsis),
                ),
                DropdownMenuItem(
                  value: 'ieeetran_research_article',
                  child: Text('IEEEtran Two-Column Research Paper', overflow: TextOverflow.ellipsis),
                ),
              ],
              onChanged: (val) {
                if (val != null) {
                  setState(() {
                    _documentTemplate = val;
                    if (val == 'ieee_conference' || val == 'ieeetran_research_article') {
                      _pageLayout = 'two_column_academic';
                      _citationStyle = 'ieee';
                    }
                  });
                }
              },
            ),
            if (_documentTemplate == 'ieeetran_research_article') ...[
              const SizedBox(height: 8),
              SwitchListTile(
                key: const ValueKey('switch-ieeetran-index-terms'),
                dense: true,
                contentPadding: EdgeInsets.zero,
                title: const Text('Include Index Terms block (Optional)'),
                subtitle: const Text('Off by default to match IEEEtran reference layout.'),
                value: _includeIndexTerms,
                onChanged: (val) => setState(() => _includeIndexTerms = val),
              ),
              SwitchListTile(
                key: const ValueKey('switch-ieeetran-preprint-overlay'),
                dense: true,
                contentPadding: EdgeInsets.zero,
                title: const Text('arXiv Preprint Margin Stamp (Optional)'),
                subtitle: const Text('Disabled by default; renders supplied arXiv metadata vertically on page 1.'),
                value: _preprintOverlayEnabled,
                onChanged: (val) => setState(() => _preprintOverlayEnabled = val),
              ),
              if (_preprintOverlayEnabled) ...[
                const SizedBox(height: 6),
                TextField(
                  controller: _arxivIdController,
                  decoration: const InputDecoration(
                    labelText: 'arXiv Identifier (e.g. 2607.01904)',
                    isDense: true,
                  ),
                ),
                const SizedBox(height: 6),
                Row(
                  children: [
                    Expanded(
                      child: TextField(
                        controller: _arxivVersionController,
                        decoration: const InputDecoration(
                          labelText: 'Version (e.g. v3)',
                          isDense: true,
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: TextField(
                        controller: _arxivSubjectController,
                        decoration: const InputDecoration(
                          labelText: 'Subject (e.g. cs.SE)',
                          isDense: true,
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 6),
                TextField(
                  controller: _arxivDateController,
                  decoration: const InputDecoration(
                    labelText: 'Submission Date (e.g. 10 Nov 2026)',
                    isDense: true,
                  ),
                ),
              ],
            ],
            const SizedBox(height: 12),
            DropdownButtonFormField<String>(
              key: const ValueKey('page-layout-selector'),
              initialValue: _pageLayout,
              isExpanded: true,
              decoration: const InputDecoration(
                labelText: 'Document page layout',
                prefixIcon: Icon(Icons.dashboard_customize_outlined),
              ),
              items: const [
                DropdownMenuItem(
                  value: 'single_column',
                  child: Text('Standard Single-Column', overflow: TextOverflow.ellipsis),
                ),
                DropdownMenuItem(
                  value: 'two_column_academic',
                  child: Text('Two-Column Academic (IEEE format)', overflow: TextOverflow.ellipsis),
                ),
              ],
              onChanged: (val) {
                if (val != null) setState(() => _pageLayout = val);
              },
            ),
            if (_pageLayout == 'two_column_academic') ...[
              const SizedBox(height: 8),
              Container(
                key: const ValueKey('two-column-academic-info-banner'),
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: Theme.of(context).colorScheme.primaryContainer.withValues(alpha: 0.2),
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(
                    color: Theme.of(context).colorScheme.primary.withValues(alpha: 0.3),
                  ),
                ),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Icon(
                      Icons.view_column_outlined,
                      size: 18,
                      color: Theme.of(context).colorScheme.primary,
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        'Two-Column Academic format arranges your paper with a full-width header (Title, Authors, Affiliation, Abstract, and Keywords) and a genuine two-column main body following standard IEEE academic publication standards. Tables, figures, and equations fit cleanly into single-column widths.',
                        style: Theme.of(context).textTheme.bodySmall?.copyWith(fontSize: 11.5),
                      ),
                    ),
                  ],
                ),
              ),
            ],
            const SizedBox(height: 12),
            CheckboxListTile(
              key: const ValueKey('checkbox-include-review-notes-appendix'),
              value: _includeReviewNotesAppendix,
              title: const Text('Include review notes appendix in exported document'),
              subtitle: const Text(
                'Adds unresolved research and editorial review notes as a separate appendix at the end of the document.',
              ),
              controlAffinity: ListTileControlAffinity.leading,
              contentPadding: EdgeInsets.zero,
              onChanged: (val) => setState(() => _includeReviewNotesAppendix = val ?? false),
            ),
          ],
        ),
      ),
    );
  }
}
