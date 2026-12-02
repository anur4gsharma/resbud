import 'package:flutter/material.dart';

import '../../data/local_project_repository.dart';
import '../export/docx_export_client.dart';
import '../export/docx_file_saver.dart';
import '../export/figure_export_resolver.dart';
import '../generation/generation_api_client.dart';
import 'paper_editor_page.dart';

/// Dedicated screen for inspecting, comparing, viewing, restoring, and exporting
/// every persisted immutable [PaperVersion] of a research manuscript.
class ManuscriptVersionsPage extends StatefulWidget {
  const ManuscriptVersionsPage({
    super.key,
    required this.project,
    required this.repository,
    required this.generationApi,
    this.exportApi,
    this.fileSaver,
    this.onOpenVersion,
    this.onVersionRestored,
  });

  final LocalProject project;
  final LocalProjectRepository repository;
  final PaperGenerationApi generationApi;
  final PaperExportApi? exportApi;
  final DocxFileSaver? fileSaver;
  final void Function(PaperVersion version, PaperWorkspaceMode mode)? onOpenVersion;
  final ValueChanged<PaperVersion>? onVersionRestored;

  @override
  State<ManuscriptVersionsPage> createState() => _ManuscriptVersionsPageState();
}

class _ManuscriptVersionsPageState extends State<ManuscriptVersionsPage> {
  late LocalProject _project;
  late Future<List<PaperVersion>> _versionsFuture;
  bool _isExporting = false;
  String? _exportingVersionId;

  @override
  void initState() {
    super.initState();
    _project = widget.project;
    _reload();
  }

  void _reload() {
    _versionsFuture = _loadProjectAndVersions();
  }

  Future<List<PaperVersion>> _loadProjectAndVersions() async {
    final refreshed = await widget.repository.getProject(_project.id);
    if (refreshed != null) {
      _project = refreshed;
    }
    final list = await widget.repository.listPaperVersions(_project.id);
    // Display newest versions first for quick access while preserving versionNumber order.
    return list.reversed.toList(growable: false);
  }

  String _formatTimestamp(DateTime utc) {
    final local = utc.toLocal();
    const months = [
      'January',
      'February',
      'March',
      'April',
      'May',
      'June',
      'July',
      'August',
      'September',
      'October',
      'November',
      'December',
    ];
    final h = local.hour.toString().padLeft(2, '0');
    final m = local.minute.toString().padLeft(2, '0');
    return '${local.day} ${months[local.month - 1]} ${local.year} · $h:$m';
  }

  void _showMessage(String message, {bool isError = false}) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(message),
        backgroundColor: isError ? Colors.red.shade700 : null,
      ),
    );
  }

  Future<void> _openVersion(PaperVersion version, PaperWorkspaceMode mode) async {
    if (widget.onOpenVersion != null) {
      Navigator.of(context).pop();
      widget.onOpenVersion!(version, mode);
      return;
    }
    await Navigator.of(context).push<void>(
      MaterialPageRoute(
        builder: (_) => PaperEditorPage(
          project: _project,
          initialVersion: version,
          initialMode: mode,
          repository: widget.repository,
          generationApi: widget.generationApi,
          exportApi: widget.exportApi,
          fileSaver: widget.fileSaver,
        ),
      ),
    );
    if (mounted) {
      setState(_reload);
    }
  }

  String? _exportingFormat;

  Future<void> _downloadDocx(PaperVersion version) => _exportVersion(version, isPdf: false);

  Future<void> _downloadPdf(PaperVersion version) => _exportVersion(version, isPdf: true);

  Future<void> _exportVersion(PaperVersion version, {required bool isPdf}) async {
    if (_isExporting) return;
    final formatLabel = isPdf ? 'PDF' : 'DOCX';
    setState(() {
      _isExporting = true;
      _exportingVersionId = version.id;
      _exportingFormat = formatLabel;
    });
    _showMessage('Exporting Version ${version.versionNumber} to $formatLabel…');
    try {
      final exportApi = widget.exportApi ??
          DocxExportApiClient.fromEnvironment(
            tokenProvider: () => widget.repository.getSetting('session_bearer_token'),
          );
      final fileSaver = widget.fileSaver ?? LocalDocxFileSaver();
      final title = version.versionTitle.isNotEmpty ? version.versionTitle : _project.title;
      final safeBase = title.replaceAll(RegExp(r'[^a-zA-Z0-9_\-]'), '_');
      final String savedPath;
      if (isPdf) {
        final result = await exportPaperVersionPdf(
          repository: widget.repository,
          exportApi: exportApi,
          versionId: version.id,
        );
        final filename = '${safeBase}_v${version.versionNumber}.pdf';
        savedPath = await fileSaver.savePdf(
          bytes: result.bytes,
          suggestedFilename:
              result.suggestedFilename.isNotEmpty ? result.suggestedFilename : filename,
        );
      } else {
        final result = await exportPaperVersionDocx(
          repository: widget.repository,
          exportApi: exportApi,
          versionId: version.id,
        );
        final filename = '${safeBase}_v${version.versionNumber}.docx';
        savedPath = await fileSaver.saveDocx(
          bytes: result.bytes,
          suggestedFilename:
              result.suggestedFilename.isNotEmpty ? result.suggestedFilename : filename,
        );
      }
      _showMessage('Exported Version ${version.versionNumber} $formatLabel: $savedPath');
    } on DocxExportFailure catch (failure) {
      _showMessage(
        'Failed to export Version ${version.versionNumber} $formatLabel: ${failure.userMessage}',
        isError: true,
      );
    } on Object catch (error) {
      _showMessage(
        'Failed to export Version ${version.versionNumber} $formatLabel: $error',
        isError: true,
      );
    } finally {
      if (mounted) {
        setState(() {
          _isExporting = false;
          _exportingVersionId = null;
          _exportingFormat = null;
        });
      }
    }
  }

  Future<void> _restoreVersion(PaperVersion version) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('Restore Version ${version.versionNumber}?'),
        content: Text(
          'This creates a new current version containing Version ${version.versionNumber}\'s '
          'exact snapshot. All subsequent versions remain preserved.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Restore as current'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    try {
      final restored = await widget.repository.restorePaperVersion(
        projectId: _project.id,
        targetVersionId: version.id,
      );
      widget.onVersionRestored?.call(restored);
      if (mounted) {
        setState(_reload);
        _showMessage(
          'Restored Version ${version.versionNumber} as Version ${restored.versionNumber}.',
        );
      }
    } on Object catch (error) {
      _showMessage('Failed to restore version: $error', isError: true);
    }
  }

  Future<void> _deleteVersion(PaperVersion version) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('Delete Version ${version.versionNumber}?'),
        content: const Text(
          'This permanently removes this historical snapshot. Figure assets still referenced by '
          'other versions remain preserved, but exports of this deleted version will no longer be available.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: Colors.red.shade700),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Delete version'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    try {
      await widget.repository.deletePaperVersion(
        projectId: _project.id,
        versionId: version.id,
      );
      if (mounted) {
        setState(_reload);
        _showMessage('Deleted Version ${version.versionNumber}.');
      }
    } on Object catch (error) {
      _showMessage('Failed to delete version: $error', isError: true);
    }
  }

  void _openComparisonSheet(List<PaperVersion> versions) {
    if (versions.length < 2) return;
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => _VersionComparisonSheet(versions: versions),
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(
        title: const Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            Text('Manuscript Versions', overflow: TextOverflow.ellipsis),
            Text(
              'Every successful generation is preserved here.',
              style: TextStyle(fontSize: 12, fontWeight: FontWeight.normal),
              overflow: TextOverflow.ellipsis,
            ),
          ],
        ),
      ),
      body: SafeArea(
        child: FutureBuilder<List<PaperVersion>>(
          future: _versionsFuture,
          builder: (context, snapshot) {
            if (snapshot.connectionState == ConnectionState.waiting) {
              return const Center(child: CircularProgressIndicator());
            }
            if (snapshot.hasError) {
              return Center(
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(Icons.error_outline, size: 42, color: Colors.red.shade400),
                      const SizedBox(height: 12),
                      Text(
                        'Unable to load manuscript versions',
                        style: theme.textTheme.titleMedium?.copyWith(fontWeight: FontWeight.bold),
                      ),
                      const SizedBox(height: 6),
                      Text(
                        '${snapshot.error}',
                        textAlign: TextAlign.center,
                        style: theme.textTheme.bodySmall,
                      ),
                      const SizedBox(height: 16),
                      FilledButton.icon(
                        onPressed: () => setState(_reload),
                        icon: const Icon(Icons.refresh),
                        label: const Text('Retry'),
                      ),
                    ],
                  ),
                ),
              );
            }
            final versions = snapshot.data ?? const <PaperVersion>[];
            if (versions.isEmpty) {
              return Center(
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(Icons.history_toggle_off, size: 48, color: theme.colorScheme.outline),
                      const SizedBox(height: 12),
                      Text(
                        'No versions available yet',
                        style: theme.textTheme.titleMedium?.copyWith(fontWeight: FontWeight.bold),
                      ),
                      const SizedBox(height: 6),
                      const Text(
                        'Generate a research paper to create Version 1.',
                        textAlign: TextAlign.center,
                      ),
                    ],
                  ),
                ),
              );
            }

            final currentVersion = (_project.currentPaperVersionId != null
                    ? versions.where((v) => v.id == _project.currentPaperVersionId).firstOrNull
                    : null) ??
                versions.first;

            return ListView(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
              children: [
                _buildCurrentVersionBanner(theme, currentVersion, versions),
                const SizedBox(height: 16),
                for (final version in versions)
                  _buildVersionCard(
                    theme,
                    version,
                    isCurrent: version.id == currentVersion.id,
                    canDelete: versions.length > 1,
                  ),
              ],
            );
          },
        ),
      ),
    );
  }

  Widget _buildCurrentVersionBanner(
    ThemeData theme,
    PaperVersion currentVersion,
    List<PaperVersion> versions,
  ) {
    final isDark = theme.brightness == Brightness.dark;
    return Container(
      key: const ValueKey('current-version-banner'),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: isDark ? Colors.teal.shade900.withValues(alpha: 0.35) : Colors.teal.shade50,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(
          color: isDark ? Colors.teal.shade600 : Colors.teal.shade200,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.verified_outlined, color: Colors.teal.shade400, size: 20),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  'Current Version: V${currentVersion.versionNumber}',
                  style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.bold),
                ),
              ),
              if (versions.length >= 2)
                OutlinedButton.icon(
                  key: const ValueKey('button-compare-versions'),
                  onPressed: () => _openComparisonSheet(versions),
                  icon: const Icon(Icons.compare_arrows, size: 16),
                  label: const Text('Compare'),
                ),
            ],
          ),
          const SizedBox(height: 4),
          Text(
            'Last generated: ${_formatTimestamp(currentVersion.createdAt)}',
            style: theme.textTheme.bodySmall,
          ),
        ],
      ),
    );
  }

  Widget _buildVersionCard(
    ThemeData theme,
    PaperVersion version, {
    required bool isCurrent,
    required bool canDelete,
  }) {
    final paper = version.paper;
    final sections = paper['sections'] as List? ?? const [];
    final figures = paper['figures'] as List? ?? const [];
    final authors = paper['authors'] as List? ?? const [];
    final title = version.versionTitle.isNotEmpty
        ? version.versionTitle
        : (paper['title'] as String? ?? _project.title);
    final formatLabel = SavedManuscript.formatTemplateLabel(version.paperFormat);
    final citationLabel = SavedManuscript.formatCitationStyleLabel(version.citationStyle);
    final restoredFrom = version.metadata?['restored_from_version_number'];
    final isBusy = _isExporting && _exportingVersionId == version.id;

    return Card(
      key: ValueKey('manuscript-version-card-${version.versionNumber}'),
      margin: const EdgeInsets.only(bottom: 12),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(
          color: isCurrent ? Colors.teal.shade400 : theme.dividerColor.withValues(alpha: 0.4),
          width: isCurrent ? 1.5 : 1.0,
        ),
      ),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(
                  child: Wrap(
                    spacing: 8,
                    runSpacing: 4,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                        decoration: BoxDecoration(
                          color: isCurrent
                              ? Colors.teal.shade700
                              : theme.colorScheme.surfaceContainerHighest,
                          borderRadius: BorderRadius.circular(6),
                        ),
                        child: Text(
                          'Version ${version.versionNumber}',
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.bold,
                            color: isCurrent ? Colors.white : theme.colorScheme.onSurface,
                          ),
                        ),
                      ),
                      if (isCurrent)
                        Container(
                          padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
                          decoration: BoxDecoration(
                            color: Colors.teal.withValues(alpha: 0.15),
                            borderRadius: BorderRadius.circular(6),
                          ),
                          child: Text(
                            'Current',
                            style: TextStyle(
                              fontSize: 11,
                              fontWeight: FontWeight.w600,
                              color: Colors.teal.shade400,
                            ),
                          ),
                        ),
                    ],
                  ),
                ),
                Text(
                  'Saved',
                  style: TextStyle(
                    fontSize: 11,
                    fontWeight: FontWeight.w600,
                    color: Colors.green.shade400,
                  ),
                ),
                PopupMenuButton<String>(
                  key: ValueKey('version-menu-${version.versionNumber}'),
                  onSelected: (value) {
                    if (value == 'edit') {
                      _openVersion(version, PaperWorkspaceMode.editor);
                    } else if (value == 'restore') {
                      _restoreVersion(version);
                    } else if (value == 'delete') {
                      _deleteVersion(version);
                    }
                  },
                  itemBuilder: (ctx) => [
                    const PopupMenuItem(
                      value: 'edit',
                      child: ListTile(
                        dense: true,
                        leading: Icon(Icons.edit_note),
                        title: Text('Continue editing'),
                      ),
                    ),
                    if (!isCurrent)
                      const PopupMenuItem(
                        value: 'restore',
                        child: ListTile(
                          dense: true,
                          leading: Icon(Icons.restore),
                          title: Text('Restore as current'),
                        ),
                      ),
                    if (canDelete)
                      PopupMenuItem(
                        value: 'delete',
                        child: ListTile(
                          dense: true,
                          leading: Icon(Icons.delete_outline, color: Colors.red.shade400),
                          title: Text(
                            'Delete version',
                            style: TextStyle(color: Colors.red.shade400),
                          ),
                        ),
                      ),
                  ],
                ),
              ],
            ),
            const SizedBox(height: 6),
            Text(
              title,
              style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w600),
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
            ),
            const SizedBox(height: 4),
            Text(
              '${version.generationType.label} · Generated ${_formatTimestamp(version.createdAt)}',
              style: theme.textTheme.bodySmall,
            ),
            const SizedBox(height: 2),
            Text(
              '$formatLabel · $citationLabel citations',
              style: theme.textTheme.bodySmall?.copyWith(color: theme.colorScheme.onSurfaceVariant),
            ),
            const SizedBox(height: 4),
            Text(
              '${sections.length} sections · ${figures.length} figures'
              '${authors.isNotEmpty ? ' · ${authors.length} authors' : ''}',
              style: theme.textTheme.bodySmall?.copyWith(color: theme.colorScheme.onSurfaceVariant),
            ),
            if (restoredFrom != null ||
                (version.userDescription != null && version.userDescription!.isNotEmpty)) ...[
              const SizedBox(height: 4),
              Text(
                version.userDescription ?? 'Restored from Version $restoredFrom',
                style: theme.textTheme.bodySmall?.copyWith(fontStyle: FontStyle.italic),
              ),
            ],
            const SizedBox(height: 10),
            Wrap(
              spacing: 8,
              runSpacing: 6,
              children: [
                FilledButton.tonalIcon(
                  key: ValueKey('mv-view-${version.versionNumber}'),
                  onPressed: () => _openVersion(version, PaperWorkspaceMode.document),
                  icon: const Icon(Icons.visibility_outlined, size: 16),
                  label: const Text('View'),
                ),
                OutlinedButton.icon(
                  key: ValueKey('mv-docx-${version.versionNumber}'),
                  onPressed: isBusy ? null : () => _downloadDocx(version),
                  icon: isBusy && _exportingFormat == 'DOCX'
                      ? const SizedBox(
                          width: 14,
                          height: 14,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.description_outlined, size: 16),
                  label: const Text('Download DOCX'),
                ),
                OutlinedButton.icon(
                  key: ValueKey('mv-pdf-${version.versionNumber}'),
                  onPressed: isBusy ? null : () => _downloadPdf(version),
                  icon: isBusy && _exportingFormat == 'PDF'
                      ? const SizedBox(
                          width: 14,
                          height: 14,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.picture_as_pdf_outlined, size: 16),
                  label: const Text('Download PDF'),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _VersionComparisonSheet extends StatefulWidget {
  const _VersionComparisonSheet({required this.versions});

  final List<PaperVersion> versions;

  @override
  State<_VersionComparisonSheet> createState() => _VersionComparisonSheetState();
}

class _VersionComparisonSheetState extends State<_VersionComparisonSheet> {
  late PaperVersion _base;
  late PaperVersion _target;

  @override
  void initState() {
    super.initState();
    _target = widget.versions.first;
    _base = widget.versions.length > 1 ? widget.versions[1] : widget.versions.first;
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final baseSections = {
      for (final s in (_base.paper['sections'] as List? ?? const []))
        if (s is Map) (s['id'] ?? s['heading'] ?? '').toString(): s,
    };
    final targetSections = {
      for (final s in (_target.paper['sections'] as List? ?? const []))
        if (s is Map) (s['id'] ?? s['heading'] ?? '').toString(): s,
    };

    final addedSections = targetSections.keys.where((k) => !baseSections.containsKey(k)).toList();
    final removedSections = baseSections.keys.where((k) => !targetSections.containsKey(k)).toList();
    final changedSections = targetSections.keys
        .where(
          (k) =>
              baseSections.containsKey(k) &&
              baseSections[k]!['content'] != targetSections[k]!['content'],
        )
        .toList();

    final baseFigs = (_base.paper['figures'] as List? ?? const []).length;
    final targetFigs = (_target.paper['figures'] as List? ?? const []).length;
    final baseRefs = (_base.paper['references'] as List? ?? const []).length;
    final targetRefs = (_target.paper['references'] as List? ?? const []).length;
    final baseAuthors = (_base.paper['authors'] as List? ?? const []).toString();
    final targetAuthors = (_target.paper['authors'] as List? ?? const []).toString();

    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 16, 16, 24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Compare Versions',
              style: theme.textTheme.titleMedium?.copyWith(fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 12),
            Row(
              children: [
                Expanded(
                  child: DropdownButtonFormField<PaperVersion>(
                    initialValue: _base,
                    decoration: const InputDecoration(labelText: 'From', isDense: true),
                    items: widget.versions
                        .map(
                          (v) => DropdownMenuItem(
                            value: v,
                            child: Text('Version ${v.versionNumber}'),
                          ),
                        )
                        .toList(),
                    onChanged: (v) {
                      if (v != null) setState(() => _base = v);
                    },
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: DropdownButtonFormField<PaperVersion>(
                    initialValue: _target,
                    decoration: const InputDecoration(labelText: 'To', isDense: true),
                    items: widget.versions
                        .map(
                          (v) => DropdownMenuItem(
                            value: v,
                            child: Text('Version ${v.versionNumber}'),
                          ),
                        )
                        .toList(),
                    onChanged: (v) {
                      if (v != null) setState(() => _target = v);
                    },
                  ),
                ),
              ],
            ),
            const SizedBox(height: 16),
            _summaryRow('Changed sections', changedSections.isEmpty ? 'None' : changedSections.join(', ')),
            _summaryRow('Added sections', addedSections.isEmpty ? 'None' : addedSections.join(', ')),
            _summaryRow('Removed sections', removedSections.isEmpty ? 'None' : removedSections.join(', ')),
            _summaryRow('Figures', '$baseFigs → $targetFigs'),
            _summaryRow('References', '$baseRefs → $targetRefs'),
            _summaryRow('Author metadata', baseAuthors == targetAuthors ? 'Unchanged' : 'Updated'),
          ],
        ),
      ),
    );
  }

  Widget _summaryRow(String label, String value) => Padding(
    padding: const EdgeInsets.only(bottom: 6),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SizedBox(
          width: 130,
          child: Text(label, style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13)),
        ),
        Expanded(child: Text(value, style: const TextStyle(fontSize: 13))),
      ],
    ),
  );
}
