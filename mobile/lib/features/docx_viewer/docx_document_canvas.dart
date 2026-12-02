import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_math_fork/flutter_math.dart';

import '../generation/generation_models.dart';

/// Authentic paginated document canvas reflecting reference academic typography
/// (Times New Roman serif, 1-inch margins, 1.15 line spacing, 18pt title, 12pt H1).
class DocxDocumentCanvas extends StatefulWidget {
  const DocxDocumentCanvas({
    super.key,
    required this.paper,
    this.zoom = 1.0,
    this.onPageCountResolved,
    this.scrollController,
  });

  final PaperDraftPayload paper;
  final double zoom;
  final ValueChanged<int>? onPageCountResolved;
  final ScrollController? scrollController;

  @override
  State<DocxDocumentCanvas> createState() => _DocxDocumentCanvasState();
}

const String _academicFontFamily = 'Times New Roman';
const List<String> _academicFontFallback = [
  'Times New Roman',
  'Times',
  'Liberation Serif',
  'Nimbus Roman',
  'serif',
];

class _DocxDocumentCanvasState extends State<DocxDocumentCanvas> {
  // A4 dimensions at 96 DPI: 794 x 1123 px; US Letter at 96 DPI: 816 x 1056 px
  static const double _basePageWidth = 794.0;
  static const double _basePageMinHeight = 1123.0;
  static const double _baseMargin = 72.0; // 1 inch margin

  bool get _isIeeeTran =>
      widget.paper.documentTemplate == 'ieeetran_research_article';

  static const List<String> _authorSymbolMarkers = [
    '*',
    '†',
    '‡',
    '§',
    '¶',
    '‖',
    '**',
    '††',
    '‡‡',
  ];

  late final ScrollController _internalScrollController;

  ScrollController get _activeScrollController =>
      widget.scrollController ?? _internalScrollController;

  @override
  void initState() {
    super.initState();
    _internalScrollController = ScrollController();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _reportPageCount();
    });
  }

  @override
  void didUpdateWidget(covariant DocxDocumentCanvas oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.paper != widget.paper) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        _reportPageCount();
      });
    }
  }

  @override
  void dispose() {
    _internalScrollController.dispose();
    super.dispose();
  }

  int _calculateEstimatedPages() {
    int totalWords = widget.paper.title.split(RegExp(r'\s+')).length +
        widget.paper.abstractText.split(RegExp(r'\s+')).length;
    for (final section in widget.paper.sections) {
      totalWords += section.heading.split(RegExp(r'\s+')).length;
      totalWords += section.content.split(RegExp(r'\s+')).length;
    }
    for (final ref in widget.paper.references) {
      totalWords += ref.text.split(RegExp(r'\s+')).length;
    }
    // Academic page density: ~400-500 words per page with headings & spacing
    final pages = (totalWords / 450).ceil();
    return pages < 1 ? 1 : pages;
  }

  void _reportPageCount() {
    final pages = _calculateEstimatedPages();
    widget.onPageCountResolved?.call(pages);
  }

  @override
  Widget build(BuildContext context) {
    final zoom = widget.zoom.clamp(0.4, 2.5);
    final pageWidth = (_isIeeeTran ? 816.0 : _basePageWidth) * zoom;
    final minPageHeight = (_isIeeeTran ? 1056.0 : _basePageMinHeight) * zoom;
    final margin = (_isIeeeTran ? 65.0 : _baseMargin) * zoom;

    final estimatedPages = _calculateEstimatedPages();

    return Container(
      color: const Color(0xFF525659), // Classic PDF / Word Reader dark neutral background
      child: SingleChildScrollView(
        key: const ValueKey('docx-document-canvas-scroll-view'),
        controller: _activeScrollController,
        scrollDirection: Axis.vertical,
        padding: EdgeInsets.symmetric(vertical: 24.0 * zoom),
        child: SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          padding: const EdgeInsets.symmetric(horizontal: 16.0),
          child: Center(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: _buildAllPages(
                estimatedPages,
                pageWidth,
                minPageHeight,
                margin,
                zoom,
              ),
            ),
          ),
        ),
      ),
    );
  }

  List<Widget> _buildAllPages(
    int totalPages,
    double pageWidth,
    double minPageHeight,
    double margin,
    double zoom,
  ) {
    if (_isIeeeTran) {
      return _buildIeeeTranPages(totalPages, pageWidth, minPageHeight, margin, zoom);
    }

    if (totalPages <= 1) {
      return [
        _buildPageContainer(
          pageNumber: 1,
          totalPages: 1,
          pageWidth: pageWidth,
          minHeight: minPageHeight,
          margin: margin,
          zoom: zoom,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              _buildTitleSection(zoom),
              if (widget.paper.abstractText.isNotEmpty) ...[
                SizedBox(height: 18 * zoom),
                _buildAbstractSection(zoom),
              ],
              SizedBox(height: 24 * zoom),
              if (widget.paper.pageLayout == 'two_column_academic')
                _buildTwoColumnBody(widget.paper.sections, 1, zoom, includeReferences: true)
              else ...[
                for (var i = 0; i < widget.paper.sections.length; i++)
                  _buildSectionBlock(widget.paper.sections[i], i + 1, zoom),
                if (widget.paper.references.isNotEmpty) ...[
                  SizedBox(height: 24 * zoom),
                  _buildReferencesSection(zoom),
                ],
              ],
            ],
          ),
        ),
      ];
    }

    final sections = widget.paper.sections;
    final totalSections = sections.length;
    final isTwoColumn = widget.paper.pageLayout == 'two_column_academic';

    // Partition sections across totalPages
    final sectionChunks = <List<PaperSectionPayload>>[];
    if (totalSections == 0) {
      for (var i = 0; i < totalPages; i++) {
        sectionChunks.add([]);
      }
    } else if (totalSections <= totalPages) {
      for (var i = 0; i < totalPages; i++) {
        if (i < totalSections) {
          sectionChunks.add([sections[i]]);
        } else {
          sectionChunks.add([]);
        }
      }
    } else {
      final page1Count = (totalSections / totalPages).floor().clamp(1, totalSections);
      sectionChunks.add(sections.take(page1Count).toList());
      var remaining = sections.skip(page1Count).toList();
      final remainingPages = totalPages - 1;

      for (var p = 0; p < remainingPages; p++) {
        final pagesLeft = remainingPages - p;
        final count = (remaining.length / pagesLeft).ceil().clamp(1, remaining.length);
        sectionChunks.add(remaining.take(count).toList());
        remaining = remaining.skip(count).toList();
      }
    }

    var globalSectionIndex = 1;
    final pages = <Widget>[];

    for (var pageIdx = 1; pageIdx <= totalPages; pageIdx++) {
      final isFirstPage = pageIdx == 1;
      final isLastPage = pageIdx == totalPages;
      final currentChunk = sectionChunks[pageIdx - 1];
      final chunkStartIndex = globalSectionIndex;
      globalSectionIndex += currentChunk.length;

      pages.add(
        _buildPageContainer(
          pageNumber: pageIdx,
          totalPages: totalPages,
          pageWidth: pageWidth,
          minHeight: minPageHeight,
          margin: margin,
          zoom: zoom,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (isFirstPage) ...[
                _buildTitleSection(zoom),
                if (widget.paper.abstractText.isNotEmpty) ...[
                  SizedBox(height: 18 * zoom),
                  _buildAbstractSection(zoom),
                ],
                SizedBox(height: 24 * zoom),
              ] else ...[
                _buildRunningHeader(zoom),
                SizedBox(height: 18 * zoom),
              ],

              if (isTwoColumn)
                _buildTwoColumnBody(
                  currentChunk,
                  chunkStartIndex,
                  zoom,
                  includeReferences: isLastPage,
                )
              else ...[
                for (var i = 0; i < currentChunk.length; i++)
                  _buildSectionBlock(currentChunk[i], chunkStartIndex + i, zoom),
                if (isLastPage && widget.paper.references.isNotEmpty) ...[
                  SizedBox(height: 24 * zoom),
                  _buildReferencesSection(zoom),
                ],
              ],
            ],
          ),
        ),
      );
    }

    return pages;
  }

  Widget _buildRunningHeader(double zoom) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Expanded(
              child: Text(
                widget.paper.title.toUpperCase(),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                  fontSize: 8.0 * zoom,
                  color: Colors.grey.shade600,
                  letterSpacing: 0.8,
                ),
              ),
            ),
            SizedBox(width: 12 * zoom),
            Text(
              'RESBUD RESEARCH MANUSCRIPT',
              style: TextStyle(
                fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                fontSize: 7.5 * zoom,
                color: Colors.grey.shade500,
                letterSpacing: 0.8,
              ),
            ),
          ],
        ),
        SizedBox(height: 4.0 * zoom),
        Divider(color: Colors.grey.shade300, thickness: 0.5 * zoom, height: 1),
      ],
    );
  }

  List<Widget> _buildIeeeTranPages(
    int totalPages,
    double pageWidth,
    double minPageHeight,
    double margin,
    double zoom,
  ) {
    final allSections = widget.paper.sections;
    final bodySections = allSections
        .where((s) => !_isAppendixSection(s) && s.id.toLowerCase() != 'references' && s.id.toLowerCase() != 'bibliography')
        .toList();
    final appendixSections = allSections.where(_isAppendixSection).toList();
    final effectiveSections = bodySections.isNotEmpty ? bodySections : allSections;

    final sectionChunks = <List<PaperSectionPayload>>[];
    if (effectiveSections.length <= totalPages) {
      for (var i = 0; i < totalPages; i++) {
        sectionChunks.add(i < effectiveSections.length ? [effectiveSections[i]] : []);
      }
    } else {
      final page1Count = (effectiveSections.length / totalPages).floor().clamp(1, effectiveSections.length);
      sectionChunks.add(effectiveSections.take(page1Count).toList());
      var remaining = effectiveSections.skip(page1Count).toList();
      final remPages = totalPages - 1;
      for (var p = 0; p < remPages; p++) {
        final left = remPages - p;
        final count = (remaining.length / left).ceil().clamp(1, remaining.length);
        sectionChunks.add(remaining.take(count).toList());
        remaining = remaining.skip(count).toList();
      }
    }

    var globalIndex = 1;
    final pages = <Widget>[];
    final stamp = _formatPreprintStampText();

    for (var pageIdx = 1; pageIdx <= totalPages; pageIdx++) {
      final isFirstPage = pageIdx == 1;
      final isLastPage = pageIdx == totalPages;
      final chunk = sectionChunks[pageIdx - 1];
      final chunkStart = globalIndex;
      globalIndex += chunk.length;

      final bodyChild = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (isFirstPage) ...[
            _buildIeeeTranTitleAndAuthors(zoom),
            SizedBox(height: 16 * zoom),
          ],
          _buildIeeeTranTwoColumnBody(
            chunk,
            chunkStart,
            zoom,
            isFirstPage: isFirstPage,
            includeReferences: isLastPage,
            appendices: isLastPage ? appendixSections : const [],
          ),
        ],
      );

      pages.add(
        _buildPageContainer(
          pageNumber: pageIdx,
          totalPages: totalPages,
          pageWidth: pageWidth,
          minHeight: minPageHeight,
          margin: margin,
          zoom: zoom,
          preprintStamp: isFirstPage ? stamp : null,
          child: bodyChild,
        ),
      );
    }
    return pages;
  }

  static bool _isAppendixSection(PaperSectionPayload s) {
    final id = s.id.trim().toLowerCase();
    final h = s.heading.trim().toLowerCase();
    return id == 'appendix' || id.startsWith('appendix_') || h.startsWith('appendix');
  }

  String? _formatPreprintStampText() {
    final ov = widget.paper.preprintOverlay;
    if (ov == null || !ov.enabled) return null;
    final rawId = (ov.arxivId ?? '').trim();
    if (rawId.isEmpty) return null;
    var idPart = rawId.toLowerCase().startsWith('arxiv:') ? rawId : 'arXiv:$rawId';
    final ver = (ov.version ?? '').trim();
    if (ver.isNotEmpty && !idPart.endsWith(ver)) {
      idPart = '$idPart$ver';
    }
    final subj = (ov.subjectClassification ?? '').trim().replaceAll('[', '').replaceAll(']', '');
    final date = (ov.submissionDate ?? '').trim();
    return [
      idPart,
      if (subj.isNotEmpty) '[$subj]',
      if (date.isNotEmpty) date,
    ].join('  ');
  }

  ({String authorLine, List<({String marker, String text})> affils, List<String> footnotes})
      _buildIeeeTranAuthorSummary() {
    final authors = widget.paper.authors;
    final affiliations = widget.paper.affiliations ?? const <AuthorAffiliationPayload>[];
    if (authors == null || authors.isEmpty) {
      return (
        authorLine: (widget.paper.authorInfo ?? '').trim(),
        affils: [
          if ((widget.paper.affiliation ?? '').trim().isNotEmpty)
            (marker: '', text: widget.paper.affiliation!.trim()),
        ],
        footnotes: const [],
      );
    }

    final sorted = [...authors]..sort((a, b) => a.order.compareTo(b.order));
    final affById = {for (final a in affiliations) a.id: a};
    final markerByAffId = <String, String>{};
    final orderedAffs = <({String marker, String text})>[];

    String formatAff(AuthorAffiliationPayload aff) {
      final loc = [aff.city, aff.state, aff.country]
          .whereType<String>()
          .map((s) => s.trim())
          .where((s) => s.isNotEmpty)
          .join(', ');
      return [
        if (aff.department != null && aff.department!.trim().isNotEmpty) aff.department!.trim(),
        aff.institution.trim(),
        if (loc.isNotEmpty) loc,
      ].join(', ');
    }

    for (final a in sorted) {
      for (final aid in a.affiliationIds) {
        final aff = affById[aid];
        if (aff != null && !markerByAffId.containsKey(aid)) {
          final m = orderedAffs.length < _authorSymbolMarkers.length
              ? _authorSymbolMarkers[orderedAffs.length]
              : '*${orderedAffs.length + 1}';
          markerByAffId[aid] = m;
          orderedAffs.add((marker: m, text: formatAff(aff)));
        }
      }
    }

    final footnotes = <String>[];
    final seenNotes = <String>{};
    for (final a in sorted) {
      final fn = a.authorFootnote?.trim();
      if (fn != null && fn.isNotEmpty && seenNotes.add(fn)) footnotes.add(fn);
      final fund = a.fundingAcknowledgment?.trim();
      if (fund != null && fund.isNotEmpty && seenNotes.add(fund)) footnotes.add(fund);
      if (a.isCorresponding && a.email != null && a.email!.trim().isNotEmpty) {
        final cNote = 'Corresponding author: ${a.name} (${a.email!.trim()}).';
        if (seenNotes.add(cNote)) footnotes.add(cNote);
      }
    }

    return (authorLine: '', affils: orderedAffs, footnotes: footnotes);
  }

  Widget _buildIeeeTranTitleAndAuthors(double zoom) {
    final authors = widget.paper.authors;
    final affiliations = widget.paper.affiliations ?? const <AuthorAffiliationPayload>[];
    final summary = _buildIeeeTranAuthorSummary();

    final markerByAffId = <String, String>{};
    for (final aff in affiliations) {
      for (final item in summary.affils) {
        if (item.text.contains(aff.institution.trim()) && !markerByAffId.containsKey(aff.id)) {
          markerByAffId[aff.id] = item.marker;
        }
      }
    }

    final authorSpans = <InlineSpan>[];
    if (authors != null && authors.isNotEmpty) {
      final sorted = [...authors]..sort((a, b) => a.order.compareTo(b.order));
      for (var i = 0; i < sorted.length; i++) {
        final a = sorted[i];
        final markers = a.affiliationIds
            .map((id) => markerByAffId[id])
            .whereType<String>()
            .join(',');
        final hasComma = sorted.length >= 3 && i < sorted.length - 1;
        final isLastTwo = sorted.length >= 2 && i == sorted.length - 2;
        authorSpans.add(TextSpan(text: hasComma ? '${a.name},' : a.name));
        if (markers.isNotEmpty) {
          authorSpans.add(
            WidgetSpan(
              alignment: PlaceholderAlignment.top,
              child: Text(
                markers,
                style: TextStyle(
                  fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                  fontSize: 8.0 * zoom,
                  color: Colors.black,
                ),
              ),
            ),
          );
        }
        if (i < sorted.length - 1) {
          if (sorted.length == 2 || isLastTwo) {
            authorSpans.add(const TextSpan(text: ' and '));
          } else {
            authorSpans.add(const TextSpan(text: ' '));
          }
        }
      }
    } else if (summary.authorLine.isNotEmpty) {
      authorSpans.add(TextSpan(text: summary.authorLine));
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.center,
      children: [
        Text(
          widget.paper.title,
          textAlign: TextAlign.center,
          style: TextStyle(
            fontFamily: _academicFontFamily,
            fontFamilyFallback: _academicFontFallback,
            fontSize: 24.0 * zoom,
            fontWeight: FontWeight.normal,
            color: Colors.black,
            height: 1.16,
          ),
        ),
        if (authorSpans.isNotEmpty) ...[
          SizedBox(height: 12.0 * zoom),
          Text.rich(
            TextSpan(
              style: TextStyle(
                fontFamily: _academicFontFamily,
                fontFamilyFallback: _academicFontFallback,
                fontSize: 11.0 * zoom,
                color: Colors.black,
              ),
              children: authorSpans,
            ),
            textAlign: TextAlign.center,
          ),
        ],
        if (summary.affils.isNotEmpty) ...[
          SizedBox(height: 3.0 * zoom),
          Text.rich(
            TextSpan(
              style: TextStyle(
                fontFamily: _academicFontFamily,
                fontFamilyFallback: _academicFontFallback,
                fontSize: 10.0 * zoom,
                color: Colors.black,
              ),
              children: [
                for (var i = 0; i < summary.affils.length; i++) ...[
                  if (i > 0) const TextSpan(text: '   '),
                  if (summary.affils[i].marker.isNotEmpty)
                    WidgetSpan(
                      alignment: PlaceholderAlignment.top,
                      child: Text(
                        summary.affils[i].marker,
                        style: TextStyle(
                          fontFamily: _academicFontFamily,
                          fontFamilyFallback: _academicFontFallback,
                          fontSize: 7.5 * zoom,
                          color: Colors.black,
                        ),
                      ),
                    ),
                  TextSpan(text: summary.affils[i].text),
                ],
              ],
            ),
            textAlign: TextAlign.center,
          ),
        ],
      ],
    );
  }

  Widget _buildSmallCapsHeading(String text, double zoom, {bool centered = true}) {
    final spans = <InlineSpan>[];
    for (final rune in text.runes) {
      final ch = String.fromCharCode(rune);
      if (ch.toLowerCase() != ch && ch.toUpperCase() == ch) {
        spans.add(TextSpan(text: ch, style: TextStyle(fontSize: 10.0 * zoom)));
      } else {
        spans.add(TextSpan(text: ch.toUpperCase(), style: TextStyle(fontSize: 8.0 * zoom)));
      }
    }
    return Text.rich(
      TextSpan(
        style: const TextStyle(
          fontFamily: _academicFontFamily,
          fontFamilyFallback: _academicFontFallback,
          fontWeight: FontWeight.normal,
          color: Colors.black,
          height: 1.2,
        ),
        children: spans,
      ),
      textAlign: centered ? TextAlign.center : TextAlign.left,
    );
  }

  String _titleCaseForSmallCaps(String raw) {
    return raw.split(' ').map((tok) {
      if (RegExp(r'^[IVXLCDM]+\.?$').hasMatch(tok)) return tok;
      if (tok.length == 1 && RegExp(r'^[A-Z]$').hasMatch(tok)) return tok;
      if (tok.isEmpty) return tok;
      return tok[0].toUpperCase() + tok.substring(1).toLowerCase();
    }).join(' ');
  }

  Widget _buildIeeeTranTwoColumnBody(
    List<PaperSectionPayload> sections,
    int startIndex,
    double zoom, {
    required bool isFirstPage,
    bool includeReferences = false,
    List<PaperSectionPayload> appendices = const [],
  }) {
    final leftWidgets = <Widget>[];
    final rightWidgets = <Widget>[];

    if (isFirstPage && widget.paper.abstractText.trim().isNotEmpty) {
      leftWidgets.add(
        Padding(
          padding: EdgeInsets.only(bottom: 10.0 * zoom),
          child: Text.rich(
            TextSpan(
              style: TextStyle(
                fontFamily: _academicFontFamily,
                fontFamilyFallback: _academicFontFallback,
                fontSize: 9.0 * zoom,
                fontWeight: FontWeight.bold,
                height: 1.15,
                color: Colors.black,
              ),
              children: [
                WidgetSpan(child: SizedBox(width: 10.0 * zoom)),
                const TextSpan(
                  text: 'Abstract',
                  style: TextStyle(fontStyle: FontStyle.italic),
                ),
                TextSpan(text: '—${widget.paper.abstractText.trim()}'),
              ],
            ),
            textAlign: TextAlign.justify,
          ),
        ),
      );
      if (widget.paper.includeIndexTerms == true && widget.paper.keywords.isNotEmpty) {
        leftWidgets.add(
          Padding(
            padding: EdgeInsets.only(bottom: 10.0 * zoom),
            child: Text.rich(
              TextSpan(
                style: TextStyle(
                  fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                  fontSize: 9.0 * zoom,
                  fontWeight: FontWeight.bold,
                  height: 1.15,
                  color: Colors.black,
                ),
                children: [
                  WidgetSpan(child: SizedBox(width: 10.0 * zoom)),
                  const TextSpan(
                    text: 'Index Terms',
                    style: TextStyle(fontStyle: FontStyle.italic),
                  ),
                  TextSpan(text: '—${widget.paper.keywords.join(', ')}'),
                ],
              ),
              textAlign: TextAlign.justify,
            ),
          ),
        );
      }
    }

    if (sections.length == 1) {
      final sec = sections.first;
      final formattedH1 = _formatSectionHeading(sec.heading, startIndex, true);
      leftWidgets.add(
        Padding(
          padding: EdgeInsets.only(bottom: 5.0 * zoom),
          child: Center(
            child: _buildSmallCapsHeading(_titleCaseForSmallCaps(formattedH1), zoom),
          ),
        ),
      );
      final blocks = _extractContentBlocks(sec.content);
      final splitAt = (blocks.length / 2).ceil();
      for (var i = 0; i < splitAt; i++) {
        leftWidgets.add(_renderSingleBlock(blocks[i], zoom, isTwoColumn: true));
      }
      for (var i = splitAt; i < blocks.length; i++) {
        rightWidgets.add(_renderSingleBlock(blocks[i], zoom, isTwoColumn: true));
      }
    } else if (sections.isNotEmpty) {
      final half = (sections.length / 2).ceil();
      for (var i = 0; i < half; i++) {
        leftWidgets.add(_buildSectionBlock(sections[i], startIndex + i, zoom, isTwoColumn: true));
      }
      for (var i = half; i < sections.length; i++) {
        rightWidgets.add(_buildSectionBlock(sections[i], startIndex + i, zoom, isTwoColumn: true));
      }
    }

    if (includeReferences) {
      final ps = widget.paper.publicationStatements;
      if (ps != null) {
        for (final pair in [
          ('Data Availability.', ps.dataAvailability),
          ('Supplementary Material.', ps.supplementaryMaterial),
          ('Funding.', ps.funding),
          ('Conflict of Interest.', ps.conflictOfInterest),
          ('Acknowledgments.', ps.acknowledgments),
        ]) {
          final val = pair.$2?.trim();
          if (val != null && val.isNotEmpty) {
            rightWidgets.add(
              Padding(
                padding: EdgeInsets.only(top: 3.0 * zoom),
                child: Text.rich(
                  TextSpan(
                    style: TextStyle(
                      fontFamily: _academicFontFamily,
                      fontFamilyFallback: _academicFontFallback,
                      fontSize: 10.0 * zoom,
                      height: 1.2,
                      color: Colors.black,
                    ),
                    children: [
                      WidgetSpan(child: SizedBox(width: 10.0 * zoom)),
                      TextSpan(text: pair.$1, style: const TextStyle(fontWeight: FontWeight.bold)),
                      TextSpan(text: ' $val'),
                    ],
                  ),
                  textAlign: TextAlign.justify,
                ),
              ),
            );
          }
        }
      }
      if (widget.paper.references.isNotEmpty) {
        rightWidgets.add(SizedBox(height: 10 * zoom));
        rightWidgets.add(_buildReferencesSection(zoom, isTwoColumn: true));
      }
      for (var aIdx = 0; aIdx < appendices.length; aIdx++) {
        final app = appendices[aIdx];
        final letter = String.fromCharCode(65 + aIdx);
        final cleanAppTitle = app.heading
            .replaceFirst(RegExp(r'^appendix(?:\s+[A-Z0-9]+)?\s*[:.\-–—]?\s*', caseSensitive: false), '')
            .trim();
        rightWidgets.add(SizedBox(height: 12 * zoom));
        rightWidgets.add(Center(child: _buildSmallCapsHeading('Appendix $letter', zoom)));
        rightWidgets.add(Center(child: _buildSmallCapsHeading(_titleCaseForSmallCaps(cleanAppTitle.isEmpty ? 'Supplementary Section $letter' : cleanAppTitle), zoom)));
        rightWidgets.add(SizedBox(height: 5 * zoom));
        rightWidgets.add(_renderFormattedContent(app.content, zoom, isTwoColumn: true));
      }
    }

    if (isFirstPage) {
      final authorNotes = _buildIeeeTranAuthorSummary().footnotes;
      if (authorNotes.isNotEmpty) {
        leftWidgets.add(SizedBox(height: 14 * zoom));
        for (final note in authorNotes) {
          leftWidgets.add(
            Text.rich(
              TextSpan(
                style: TextStyle(
                  fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                  fontSize: 8.0 * zoom,
                  height: 1.15,
                  color: Colors.black,
                ),
                children: [
                  WidgetSpan(child: SizedBox(width: 8.0 * zoom)),
                  TextSpan(text: note),
                ],
              ),
              textAlign: TextAlign.justify,
            ),
          );
        }
      }
    }

    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: leftWidgets,
          ),
        ),
        SizedBox(width: 16 * zoom),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: rightWidgets,
          ),
        ),
      ],
    );
  }

  Widget _buildPageContainer({
    required int pageNumber,
    required int totalPages,
    required double pageWidth,
    required double minHeight,
    required double margin,
    required double zoom,
    required Widget child,
    String? preprintStamp,
  }) {
    return Container(
      key: ValueKey('docx-page-$pageNumber'),
      width: pageWidth,
      constraints: BoxConstraints(minHeight: minHeight),
      margin: EdgeInsets.only(bottom: 24.0 * zoom),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(2.0),
        boxShadow: const [
          BoxShadow(
            color: Color(0x40000000),
            blurRadius: 16.0,
            offset: Offset(0, 4),
          ),
        ],
      ),
      child: Stack(
        children: [
          Padding(
            padding: EdgeInsets.all(margin),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                child,
                SizedBox(height: 24.0 * zoom),
                Padding(
                  padding: EdgeInsets.only(top: 18.0 * zoom),
                  child: Center(
                    child: Text(
                      '$pageNumber',
                      style: TextStyle(
                        fontFamily: _academicFontFamily,
                        fontFamilyFallback: _academicFontFallback,
                        fontSize: (_isIeeeTran ? 10.0 : 9.0) * zoom,
                        color: _isIeeeTran ? Colors.black : Colors.grey.shade700,
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
          if (preprintStamp != null && preprintStamp.isNotEmpty)
            Positioned(
              left: 16.0 * zoom,
              top: 220.0 * zoom,
              child: RotatedBox(
                quarterTurns: 3,
                child: Text(
                  preprintStamp,
                  style: TextStyle(
                    fontFamily: _academicFontFamily,
                    fontFamilyFallback: _academicFontFallback,
                    fontSize: 18.0 * zoom,
                    color: Colors.grey.shade600,
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }

  Widget _buildTwoColumnBody(
    List<PaperSectionPayload> sections,
    int startIndex,
    double zoom, {
    bool includeReferences = false,
  }) {
    if (sections.isEmpty) {
      if (includeReferences && widget.paper.references.isNotEmpty) {
        return _buildReferencesSection(zoom, isTwoColumn: true);
      }
      return const SizedBox.shrink();
    }

    final leftWidgets = <Widget>[];
    final rightWidgets = <Widget>[];

    if (sections.length == 1) {
      // Single section on this page (e.g. Introduction on page 1):
      // Flow content blocks across both columns symmetrically to prevent empty right column.
      final sec = sections.first;
      final isIeee = widget.paper.documentTemplate == 'ieee_conference';
      final headingWidget = Padding(
        padding: EdgeInsets.only(bottom: 6.0 * zoom),
        child: Container(
          width: double.infinity,
          alignment: isIeee ? Alignment.center : Alignment.centerLeft,
          child: Text(
            _formatSectionHeading(sec.heading, startIndex, isIeee),
            textAlign: isIeee ? TextAlign.center : TextAlign.left,
            style: TextStyle(
              fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
              fontSize: 10.5 * zoom,
              fontWeight: FontWeight.bold,
              letterSpacing: isIeee ? 0.6 : 0.0,
              color: Colors.black,
              height: 1.25,
            ),
          ),
        ),
      );

      final blocks = _extractContentBlocks(sec.content);
      if (blocks.length <= 1) {
        leftWidgets.add(headingWidget);
        if (blocks.isNotEmpty) {
          leftWidgets.add(_renderSingleBlock(blocks[0], zoom, isTwoColumn: true));
        }
        if (includeReferences && widget.paper.references.isNotEmpty) {
          rightWidgets.add(_buildReferencesSection(zoom, isTwoColumn: true));
        }
      } else {
        final half = (blocks.length / 2).ceil();
        leftWidgets.add(headingWidget);
        for (var i = 0; i < half; i++) {
          leftWidgets.add(_renderSingleBlock(blocks[i], zoom, isTwoColumn: true));
        }
        for (var i = half; i < blocks.length; i++) {
          rightWidgets.add(_renderSingleBlock(blocks[i], zoom, isTwoColumn: true));
        }
        if (includeReferences && widget.paper.references.isNotEmpty) {
          rightWidgets.add(SizedBox(height: 14 * zoom));
          rightWidgets.add(_buildReferencesSection(zoom, isTwoColumn: true));
        }
      }
    } else {
      // Multiple sections: distribute based on block count for balanced visual columns
      final sectionWeights = sections.map((s) => _extractContentBlocks(s.content).length.clamp(1, 999)).toList();
      final totalWeight = sectionWeights.fold(0, (a, b) => a + b);
      var currentWeight = 0;
      var splitIndex = 1;
      for (var i = 0; i < sections.length; i++) {
        currentWeight += sectionWeights[i];
        if (currentWeight >= totalWeight / 2) {
          splitIndex = (i + 1).clamp(1, sections.length - 1);
          break;
        }
      }

      for (var i = 0; i < splitIndex; i++) {
        leftWidgets.add(_buildSectionBlock(sections[i], startIndex + i, zoom, isTwoColumn: true));
      }
      for (var i = splitIndex; i < sections.length; i++) {
        rightWidgets.add(_buildSectionBlock(sections[i], startIndex + i, zoom, isTwoColumn: true));
      }
      if (includeReferences && widget.paper.references.isNotEmpty) {
        rightWidgets.add(SizedBox(height: 14 * zoom));
        rightWidgets.add(_buildReferencesSection(zoom, isTwoColumn: true));
      }
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Divider(color: Colors.grey.shade400, thickness: 0.5 * zoom),
        SizedBox(height: 14 * zoom),
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: leftWidgets,
              ),
            ),
            SizedBox(width: 20 * zoom), // 6-8mm inter-column spacing
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: rightWidgets,
              ),
            ),
          ],
        ),
      ],
    );
  }

  static String _intToRoman(int n) {
    const romanMap = [
      (1000, 'M'), (900, 'CM'), (500, 'D'), (400, 'CD'),
      (100, 'C'), (90, 'XC'), (50, 'L'), (40, 'XL'),
      (10, 'X'), (9, 'IX'), (5, 'V'), (4, 'IV'), (1, 'I'),
    ];
    if (n <= 0) return 'I';
    var num = n;
    final sb = StringBuffer();
    for (final pair in romanMap) {
      while (num >= pair.$1) {
        sb.write(pair.$2);
        num -= pair.$1;
      }
    }
    return sb.toString();
  }

  String _formatSectionHeading(String rawHeading, int index, bool isIeee) {
    var clean = rawHeading.replaceFirst(RegExp(r'^\s*#+\s*'), '').trim();
    if (!isIeee) {
      return clean.startsWith(RegExp(r'\d')) ? clean : '$index. $clean';
    }
    final lower = clean.toLowerCase();
    if (lower == 'references' || lower == 'reference') return 'REFERENCES';
    if (lower == 'acknowledgment' || lower == 'acknowledgments') return 'ACKNOWLEDGMENT';
    final match = RegExp(r'^(?:[IVXLCDM]+|\d+)(?:\.|\s)\s*(.+)$', caseSensitive: false).firstMatch(clean);
    if (match != null) {
      clean = match.group(1)!.trim();
    }
    return '${_intToRoman(index)}. ${clean.toUpperCase()}';
  }

  Widget _buildStructuredAuthors(double zoom) {
    final authors = widget.paper.authors!;
    final affiliations = widget.paper.affiliations ?? const [];
    final affMap = {for (final aff in affiliations) aff.id: aff};
    final multipleAffils = affiliations.length > 1;

    final count = authors.length;
    final grid = calculateIeeeAuthorGrid(count);

    final rows = <Widget>[];
    var currentIdx = 0;
    for (final cols in grid) {
      final rowAuthors = authors.skip(currentIdx).take(cols).toList();
      currentIdx += cols;

      rows.add(
        Padding(
          padding: EdgeInsets.symmetric(vertical: 4.0 * zoom),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              for (final author in rowAuthors)
                Expanded(
                  child: Padding(
                    padding: EdgeInsets.symmetric(horizontal: 4.0 * zoom),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.center,
                      children: [
                        Text.rich(
                          TextSpan(
                            text: author.name,
                            style: TextStyle(
                              fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                              fontSize: 10.5 * zoom,
                              fontWeight: FontWeight.bold,
                              color: Colors.black,
                            ),
                            children: [
                              if (multipleAffils && author.affiliationIds.isNotEmpty) ...[
                                TextSpan(
                                  text: toSuperscriptDigits(
                                    author.affiliationIds
                                        .map((id) {
                                          final affIndex = affiliations.indexWhere((a) => a.id == id);
                                          return affIndex >= 0 ? '${affIndex + 1}' : '';
                                        })
                                        .where((s) => s.isNotEmpty)
                                        .join(','),
                                  ),
                                  style: TextStyle(
                                    fontSize: 8.0 * zoom,
                                    fontWeight: FontWeight.bold,
                                  ),
                                ),
                              ],
                              if (author.isCorresponding) ...[
                                TextSpan(
                                  text: '*',
                                  style: TextStyle(
                                    fontSize: 8.0 * zoom,
                                    fontWeight: FontWeight.bold,
                                    color: Colors.black,
                                  ),
                                ),
                              ],
                            ],
                          ),
                          textAlign: TextAlign.center,
                        ),
                        if (author.roleOrTitle != null && author.roleOrTitle!.isNotEmpty) ...[
                          SizedBox(height: 1 * zoom),
                          Text(
                            author.roleOrTitle!,
                            textAlign: TextAlign.center,
                            style: TextStyle(
                              fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                              fontSize: 8.5 * zoom,
                              color: Colors.grey.shade800,
                            ),
                          ),
                        ],
                        ...() {
                          final authorAffs = author.affiliationIds
                              .map((id) => affMap[id])
                              .whereType<AuthorAffiliationPayload>()
                              .toList();
                          final effectiveAffs = authorAffs.isNotEmpty
                              ? authorAffs
                              : (affiliations.length == 1 ? [affiliations.first] : <AuthorAffiliationPayload>[]);
                          if (effectiveAffs.isEmpty) return <Widget>[];
                          final affWidgets = <Widget>[];
                          for (final effectiveAff in effectiveAffs) {
                            if (effectiveAff.department != null && effectiveAff.department!.isNotEmpty) {
                              affWidgets.add(
                                Text(
                                  effectiveAff.department!,
                                  textAlign: TextAlign.center,
                                  style: TextStyle(
                                    fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                                    fontSize: 8.5 * zoom,
                                    fontStyle: FontStyle.italic,
                                    color: Colors.black87,
                                  ),
                                ),
                              );
                            }
                            if (effectiveAff.institution.isNotEmpty) {
                              affWidgets.add(
                                Text(
                                  effectiveAff.institution,
                                  textAlign: TextAlign.center,
                                  style: TextStyle(
                                    fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                                    fontSize: 8.5 * zoom,
                                    fontStyle: FontStyle.italic,
                                    color: Colors.black87,
                                  ),
                                ),
                              );
                            }
                            final loc = [effectiveAff.city, effectiveAff.country]
                                .whereType<String>()
                                .where((s) => s.isNotEmpty)
                                .join(', ');
                            if (loc.isNotEmpty) {
                              affWidgets.add(
                                Text(
                                  loc,
                                  textAlign: TextAlign.center,
                                  style: TextStyle(
                                    fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                                    fontSize: 8.5 * zoom,
                                    color: Colors.black87,
                                  ),
                                ),
                              );
                            }
                          }
                          return affWidgets;
                        }(),
                        if (author.email != null && author.email!.isNotEmpty) ...[
                          SizedBox(height: 1 * zoom),
                          Text(
                            author.email!,
                            textAlign: TextAlign.center,
                            style: TextStyle(
                              fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                              fontSize: 8.5 * zoom,
                              color: Colors.blue.shade900,
                            ),
                          ),
                        ],
                        if (author.orcid != null && author.orcid!.isNotEmpty) ...[
                          SizedBox(height: 1 * zoom),
                          Text(
                            'ORCID: ${author.orcid}',
                            textAlign: TextAlign.center,
                            style: TextStyle(
                              fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                              fontSize: 7.5 * zoom,
                              color: Colors.grey.shade700,
                            ),
                          ),
                        ],
                      ],
                    ),
                  ),
                ),
            ],
          ),
        ),
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: rows,
    );
  }

  Widget _buildTitleSection(double zoom) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.center,
      children: [
        Padding(
          padding: EdgeInsets.symmetric(horizontal: 16.0 * zoom, vertical: 8.0 * zoom),
          child: Text(
            widget.paper.title,
            textAlign: TextAlign.center,
            style: TextStyle(
              fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
              fontSize: 18.0 * zoom,
              fontWeight: FontWeight.bold,
              color: Colors.black,
              height: 1.25,
            ),
          ),
        ),
        if (widget.paper.authors != null && widget.paper.authors!.isNotEmpty) ...[
          _buildStructuredAuthors(zoom),
        ] else ...[
          if (widget.paper.authorInfo != null && widget.paper.authorInfo!.trim().isNotEmpty) ...[
            Padding(
              padding: EdgeInsets.symmetric(horizontal: 20.0 * zoom, vertical: 2.0 * zoom),
              child: Text(
                widget.paper.authorInfo!.trim(),
                textAlign: TextAlign.center,
                style: TextStyle(
                  fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                  fontSize: 11.0 * zoom,
                  fontWeight: FontWeight.bold,
                  color: Colors.black87,
                ),
              ),
            ),
          ],
          if (widget.paper.affiliation != null && widget.paper.affiliation!.trim().isNotEmpty) ...[
            Padding(
              padding: EdgeInsets.symmetric(horizontal: 20.0 * zoom, vertical: 1.0 * zoom),
              child: Text(
                widget.paper.affiliation!.trim(),
                textAlign: TextAlign.center,
                style: TextStyle(
                  fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                  fontSize: 9.5 * zoom,
                  fontStyle: FontStyle.italic,
                  color: Colors.black54,
                ),
              ),
            ),
          ],
        ],
        SizedBox(height: 14 * zoom),
      ],
    );
  }

  Widget _buildAbstractSection(double zoom) {
    if (widget.paper.abstractText.trim().isEmpty) return const SizedBox.shrink();

    final isIeee = widget.paper.documentTemplate == 'ieee_conference';
    if (isIeee) {
      return Padding(
        padding: EdgeInsets.symmetric(horizontal: 16.0 * zoom, vertical: 4.0 * zoom),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text.rich(
              TextSpan(
                style: TextStyle(
                  fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                  fontSize: 9.0 * zoom,
                  height: 1.25,
                  color: Colors.black,
                ),
                children: [
                  const TextSpan(
                    text: 'Abstract—',
                    style: TextStyle(fontWeight: FontWeight.bold, fontStyle: FontStyle.italic),
                  ),
                  TextSpan(
                    text: ' ${widget.paper.abstractText.trim()}',
                    style: const TextStyle(fontWeight: FontWeight.bold),
                  ),
                ],
              ),
              textAlign: TextAlign.justify,
            ),
            if (widget.paper.keywords.isNotEmpty) ...[
              SizedBox(height: 6.0 * zoom),
              Text.rich(
                TextSpan(
                  style: TextStyle(
                    fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                    fontSize: 9.0 * zoom,
                    height: 1.25,
                    color: Colors.black,
                  ),
                  children: [
                    const TextSpan(
                      text: 'Index Terms—',
                      style: TextStyle(fontWeight: FontWeight.bold, fontStyle: FontStyle.italic),
                    ),
                    TextSpan(
                      text: ' ${widget.paper.keywords.join(', ')}',
                    ),
                  ],
                ),
              ),
            ],
            SizedBox(height: 8.0 * zoom),
          ],
        ),
      );
    }

    return Padding(
      padding: EdgeInsets.symmetric(horizontal: 20.0 * zoom, vertical: 6.0 * zoom),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.center,
        children: [
          Text(
            'ABSTRACT',
            textAlign: TextAlign.center,
            style: TextStyle(
              fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
              fontSize: 10.0 * zoom,
              fontWeight: FontWeight.bold,
              letterSpacing: 1.2,
              color: Colors.black,
            ),
          ),
          SizedBox(height: 8 * zoom),
          Text(
            widget.paper.abstractText,
            textAlign: TextAlign.justify,
            style: TextStyle(
              fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
              fontSize: 10.0 * zoom,
              height: 1.35,
              color: Colors.black,
            ),
          ),
          if (widget.paper.keywords.isNotEmpty) ...[
            SizedBox(height: 8.0 * zoom),
            Align(
              alignment: Alignment.centerLeft,
              child: RichText(
                textAlign: TextAlign.justify,
                text: TextSpan(
                  style: TextStyle(
                    fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                    fontSize: 9.5 * zoom,
                    height: 1.3,
                    color: Colors.black,
                  ),
                  children: [
                    const TextSpan(
                      text: 'Index Terms— ',
                      style: TextStyle(fontWeight: FontWeight.bold, fontStyle: FontStyle.italic),
                    ),
                    TextSpan(text: widget.paper.keywords.join(', ')),
                  ],
                ),
              ),
            ),
          ],
          SizedBox(height: 16.0 * zoom),
        ],
      ),
    );
  }

  Widget _buildSectionBlock(
    PaperSectionPayload section,
    int index,
    double zoom, {
    bool isTwoColumn = false,
  }) {
    return Padding(
      padding: EdgeInsets.only(bottom: (isTwoColumn ? 14.0 : 18.0) * zoom),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // Section Heading (H1 / H2) with clean markdown stripping
          Builder(
            builder: (context) {
              if (_isIeeeTran) {
                final formattedHeading = _formatSectionHeading(section.heading, index, true);
                return Container(
                  width: double.infinity,
                  alignment: Alignment.center,
                  child: _buildSmallCapsHeading(_titleCaseForSmallCaps(formattedHeading), zoom),
                );
              }
              final isIeee = widget.paper.documentTemplate == 'ieee_conference';
              final formattedHeading = _formatSectionHeading(section.heading, index, isIeee);
              return Container(
                width: double.infinity,
                alignment: isIeee ? Alignment.center : Alignment.centerLeft,
                child: Text(
                  formattedHeading,
                  textAlign: isIeee ? TextAlign.center : TextAlign.left,
                  style: TextStyle(
                    fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                    fontSize: (isTwoColumn ? 10.5 : 12.0) * zoom,
                    fontWeight: FontWeight.bold,
                    letterSpacing: isIeee ? 0.6 : 0.0,
                    color: Colors.black,
                    height: 1.25,
                  ),
                ),
              );
            },
          ),
          SizedBox(height: (isTwoColumn ? 4 : 6) * zoom),
          // Section Content rendered as formatted paragraphs
          _renderFormattedContent(section.content, zoom, isTwoColumn: isTwoColumn),
        ],
      ),
    );
  }

  static List<String> _extractContentBlocks(String content) {
    if (content.trim().isEmpty) return [];
    final rawBlocks = content.split('\n\n');
    final blocks = <String>[];
    for (final b in rawBlocks) {
      final lines = b.split('\n');
      final currentProse = StringBuffer();
      for (final line in lines) {
        final trimmedLine = line.trim();
        if (trimmedLine.startsWith('#')) {
          if (currentProse.isNotEmpty) {
            blocks.add(currentProse.toString().trim());
            currentProse.clear();
          }
          blocks.add(trimmedLine);
        } else {
          if (currentProse.isNotEmpty) currentProse.writeln();
          currentProse.write(line);
        }
      }
      if (currentProse.isNotEmpty) {
        blocks.add(currentProse.toString().trim());
      }
    }
    return blocks.where((b) => b.trim().isNotEmpty).toList();
  }

  Widget _buildSubheadingBlock(
    String headingText,
    int level,
    double zoom, {
    bool isTwoColumn = false,
  }) {
    final fontSize = switch (level) {
      1 => (isTwoColumn ? 11.5 : 13.0) * zoom,
      2 => (isTwoColumn ? 10.8 : 12.0) * zoom,
      3 => (isTwoColumn ? 10.0 : 11.0) * zoom,
      _ => (isTwoColumn ? 9.5 : 10.2) * zoom,
    };
    final isItalic = level >= 3;
    final isBold = level <= 3;

    return Padding(
      padding: EdgeInsets.only(
        top: (level <= 2 ? 10.0 : 7.0) * zoom,
        bottom: 4.0 * zoom,
      ),
      child: _isIeeeTran
          ? Text.rich(
              TextSpan(
                style: TextStyle(
                  fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                  fontSize: 10.0 * zoom,
                  height: 1.2,
                  color: Colors.black,
                ),
                children: [
                  if (level >= 3) WidgetSpan(child: SizedBox(width: 20.0 * zoom)),
                  TextSpan(
                    text: headingText,
                    style: const TextStyle(
                      fontWeight: FontWeight.normal,
                      fontStyle: FontStyle.italic,
                    ),
                  ),
                ],
              ),
            )
          : Text(
              headingText,
              style: TextStyle(
                fontFamily: _academicFontFamily,
                fontFamilyFallback: _academicFontFallback,
                fontSize: fontSize,
                fontWeight: isBold ? FontWeight.bold : FontWeight.normal,
                fontStyle: isItalic ? FontStyle.italic : FontStyle.normal,
                color: Colors.black87,
                height: 1.25,
              ),
            ),
    );
  }

  Widget _renderSingleBlock(String block, double zoom, {bool isTwoColumn = false}) {
    final trimmed = block.trim();
    if (trimmed.isEmpty) return const SizedBox.shrink();

    // 1. Markdown headings (#, ##, ###, ####)
    if (trimmed.startsWith('#')) {
      final levelMatch = RegExp(r'^(#{1,6})\s*(.*)$').firstMatch(trimmed);
      if (levelMatch != null) {
        final level = levelMatch.group(1)!.length;
        final headingText = levelMatch.group(2)!.trim();
        return _buildSubheadingBlock(headingText, level, zoom, isTwoColumn: isTwoColumn);
      }
    }

    // 2. Markdown table
    if (trimmed.contains('|') &&
        (trimmed.contains('---') ||
            trimmed.split('\n').where((l) => l.trim().startsWith('|')).length >= 2)) {
      return _buildMarkdownTable(trimmed, zoom);
    }

    // 3. Figure / illustration markdown
    if (trimmed.startsWith('![') && trimmed.contains('](') && trimmed.endsWith(')')) {
      return _buildFigureBlock(trimmed, zoom);
    }

    // 4. Chart specification
    if (trimmed.startsWith('```chart') && trimmed.endsWith('```')) {
      return _buildChartBlock(trimmed, zoom);
    }

    // 5. Bullet or numbered list
    if (trimmed.startsWith('- ') ||
        trimmed.startsWith('* ') ||
        trimmed.startsWith(RegExp(r'^\d+\.'))) {
      return _buildListBlock(trimmed, zoom);
    }

    // 6. Block math equation
    if ((trimmed.startsWith(r'$$') && trimmed.endsWith(r'$$') && trimmed.length > 4) ||
        (trimmed.startsWith(r'\[') && trimmed.endsWith(r'\]') && trimmed.length > 4) ||
        RegExp(r'^\\begin\{(?:equation|align|aligned|gather|matrix|pmatrix|bmatrix|vmatrix|cases)\*?\}[\s\S]*?\\end\{(?:equation|align|aligned|gather|matrix|pmatrix|bmatrix|vmatrix|cases)\*?\}$').hasMatch(trimmed)) {
      return _buildMathEquationBlock(trimmed, zoom);
    }

    // 7. Enforce block-level math: split paragraph on embedded equations
    final subWidgets = _splitAndRenderParagraphWithEquations(trimmed, zoom);
    if (subWidgets.length == 1) return subWidgets.first;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: subWidgets);
  }

  Widget _renderFormattedContent(
    String content,
    double zoom, {
    bool isTwoColumn = false,
  }) {
    if (content.trim().isEmpty) {
      return Text(
        '[Section content pending synthesis]',
        style: TextStyle(
          fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
          fontSize: 10.5 * zoom,
          fontStyle: FontStyle.italic,
          color: Colors.grey.shade600,
        ),
      );
    }

    final blocks = _extractContentBlocks(content);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: blocks
          .map((b) => _renderSingleBlock(b, zoom, isTwoColumn: isTwoColumn))
          .toList(),
    );
  }

  static final RegExp _mathExtractRegex = RegExp(
    r'(`[^`\n]+`)|'
    r'(\\\$)|'
    r'(\\begin\{(?:equation|align|aligned|gather|matrix|pmatrix|bmatrix|vmatrix|cases)\*?\}[\s\S]*?\\end\{(?:equation|align|aligned|gather|matrix|pmatrix|bmatrix|vmatrix|cases)\*?\})|'
    r'(\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\])|'
    r'(\\\([\s\S]*?\\\))|'
    r'((?<!\\)\$(?!\s)(?!\d+(?:[.,]\d+)?(?:\s|[.,;:!?]|$))(?:[^$\n\\]|\\.)+?(?<!\s)\$(?!\d))',
  );

  static final RegExp _inlineProseTokenRegex = RegExp(
    r'(`[^`\n]+`)|'
    r'(\\\$)|'
    r'(\\\([\s\S]*?\\\))|'
    r'((?<!\\)\$(?!\s)(?!\d+(?:[.,]\d+)?(?:\s|[.,;:!?]|$))(?:[^$\n\\]|\\.)+?(?<!\s)\$(?!\d))|'
    r'(\*\*\*[^*]+\*\*\*|___[^_]+___)|'
    r'(\*\*[^*]+\*\*|__[^_]+__)|'
    r'(\*[^*\n]+\*|(?<=\s)_[^_\n]+_(?=\s|[.,;:!?]|$))',
  );

  static bool _isBigEquation(Match m, String fullText) {
    // 1. Explicit display environments or delimiters
    if (m.group(3) != null) return true; // \begin{...} ... \end{...}
    if (m.group(4) != null) return true; // $$...$$ or \[...\]

    final raw = m.group(0)!;
    if (raw.startsWith(r'$$') || raw.startsWith(r'\[')) return true;

    // 2. Multiline math with explicit LaTeX newline breaks
    if (raw.contains(r'\\')) return true;

    // 3. Standalone equation occupying entire paragraph
    if (fullText.trim() == raw.trim()) {
      return true;
    }

    final inner = _cleanMathSource(raw);

    // 4. Complete standalone equation definitions embedded in prose
    // e.g. "... is defined as $O(S) = \prod_{i=1}^n f(P_i, C_i)$, where ..."
    if ((inner.contains('=') || inner.contains(':=') || inner.contains(r'\equiv') || inner.contains(r'\approx')) &&
        inner.length >= 15 &&
        (inner.contains(r'\sum') || inner.contains(r'\prod') || inner.contains(r'\int') || inner.contains(r'\frac') || inner.contains(r'\sqrt'))) {
      return true;
    }

    // 5. Explicit author inline delimiters ($...$ and \(...\)) strictly remain inline
    return false;
  }

  static String _cleanPreEquationProse(String text) {
    var cleaned = text.trim();
    if (cleaned.isEmpty || RegExp(r'^[.,;:!?]+$').hasMatch(cleaned)) {
      return '';
    }
    cleaned = cleaned.replaceAll(RegExp(r'[,;]+$'), '').trim();
    if (RegExp(r'\b(?:calculated|defined|written|expressed|represented|formulated|given)\s+as$', caseSensitive: false).hasMatch(cleaned)) {
      cleaned = cleaned.replaceAll(RegExp(r'\s+as$', caseSensitive: false), ' as follows:');
    } else if (RegExp(r'\bas$', caseSensitive: false).hasMatch(cleaned)) {
      cleaned = cleaned.replaceAll(RegExp(r'\bas$', caseSensitive: false), 'as follows:');
    } else if (RegExp(r'\b(?:is|given by|satisfies|satisfying|becomes|yields|minimizes the loss)$', caseSensitive: false).hasMatch(cleaned)) {
      if (!cleaned.endsWith(':')) {
        cleaned += ':';
      }
    }
    return cleaned;
  }

  static String _cleanPostEquationProse(String text) {
    var cleaned = text.trim();
    if (cleaned.isEmpty || RegExp(r'^[.,;:!?]+$').hasMatch(cleaned)) {
      return '';
    }
    cleaned = cleaned.replaceAll(RegExp(r'^[,\s;]+'), '').trim();
    if (cleaned.isEmpty || RegExp(r'^[.,;:!?]+$').hasMatch(cleaned)) {
      return '';
    }
    return cleaned;
  }

  static String _cleanMathSource(String raw) {
    var c = raw.trim();
    if ((c.startsWith(r'$$') && c.endsWith(r'$$')) || (c.startsWith(r'\[') && c.endsWith(r'\]'))) {
      return c.substring(2, c.length - 2).trim();
    }
    if (c.startsWith(r'\(') && c.endsWith(r'\)')) {
      return c.substring(2, c.length - 2).trim();
    }
    if (c.startsWith(r'$') && c.endsWith(r'$')) {
      return c.substring(1, c.length - 1).trim();
    }
    return c;
  }

  List<Widget> _splitAndRenderParagraphWithEquations(String text, double zoom) {
    final matches = _mathExtractRegex
        .allMatches(text)
        .where((m) => m.group(1) == null && m.group(2) == null && _isBigEquation(m, text))
        .toList();

    if (matches.isEmpty) {
      return [_buildProseParagraph(text, zoom)];
    }

    final widgets = <Widget>[];
    var cursor = 0;

    for (var i = 0; i < matches.length; i++) {
      final m = matches[i];
      final preText = text.substring(cursor, m.start).trim();
      if (preText.isNotEmpty) {
        final cleanedPre = _cleanPreEquationProse(preText);
        if (cleanedPre.isNotEmpty) {
          widgets.add(_buildProseParagraph(cleanedPre, zoom));
        }
      }

      final mathSource = _cleanMathSource(m.group(0)!);
      final trailingRest = text.substring(m.end);
      final numMatch = RegExp(r'^\s*\(([0-9]+)\)').firstMatch(trailingRest);
      String? eqNum;
      if (numMatch != null) {
        eqNum = numMatch.group(1);
        cursor = m.end + numMatch.end;
      } else {
        cursor = m.end;
      }
      widgets.add(_buildMathEquationBlock(mathSource, zoom, equationNumber: eqNum));
    }

    final postText = text.substring(cursor).trim();
    if (postText.isNotEmpty) {
      final cleanedPost = _cleanPostEquationProse(postText);
      if (cleanedPost.isNotEmpty) {
        widgets.add(_buildProseParagraph(cleanedPost, zoom));
      }
    }

    return widgets;
  }

  Widget _buildMathEquationBlock(String equationText, double zoom, {String? equationNumber}) {
    var cleanLatex = _cleanMathSource(equationText);
    String? resolvedNum = equationNumber;
    final tagMatch = RegExp(r'\\tag\{([0-9]+)\}').firstMatch(cleanLatex);
    if (tagMatch != null) {
      resolvedNum ??= tagMatch.group(1);
      cleanLatex = cleanLatex.replaceAll(tagMatch.group(0)!, '').trim();
    }

    final mathWidget = SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: Math.tex(
        cleanLatex,
        mathStyle: MathStyle.display,
        textStyle: TextStyle(
          fontSize: 11.5 * zoom,
          color: Colors.black,
        ),
        onErrorFallback: (_) => Text(
          '[Warning: Unsupported mathematical syntax] $cleanLatex',
          style: TextStyle(
            fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
            fontStyle: FontStyle.italic,
            fontSize: 10.5 * zoom,
            color: const Color(0xFFCC0000),
          ),
        ),
      ),
    );

    return Padding(
      padding: EdgeInsets.symmetric(vertical: 10.0 * zoom),
      child: resolvedNum != null
          ? Row(
              crossAxisAlignment: CrossAxisAlignment.center,
              children: [
                Expanded(
                  child: Center(child: mathWidget),
                ),
                Padding(
                  padding: EdgeInsets.only(left: 8.0 * zoom),
                  child: Text(
                    '($resolvedNum)',
                    style: TextStyle(
                      fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                      fontSize: 10.5 * zoom,
                      color: Colors.black,
                    ),
                  ),
                ),
              ],
            )
          : Center(child: mathWidget),
    );
  }

  Widget _buildProseParagraph(String text, double zoom) {
    final bodyStyle = TextStyle(
      fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
      fontSize: 10.5 * zoom,
      height: 1.35,
      color: const Color(0xFF111111),
    );

    if (!text.contains(r'$') && !text.contains(r'\(') && !text.contains('`') && !text.contains('*') && !text.contains('_')) {
      return Padding(
        padding: EdgeInsets.only(bottom: 8.0 * zoom),
        child: Text(
          text,
          textAlign: TextAlign.justify,
          style: bodyStyle,
        ),
      );
    }

    final matches = _inlineProseTokenRegex.allMatches(text);
    if (matches.isEmpty) {
      return Padding(
        padding: EdgeInsets.only(bottom: 8.0 * zoom),
        child: Text(
          text,
          textAlign: TextAlign.justify,
          style: bodyStyle,
        ),
      );
    }

    final spans = <InlineSpan>[];
    var lastIndex = 0;

    for (final match in matches) {
      if (match.start > lastIndex) {
        spans.add(TextSpan(
          text: text.substring(lastIndex, match.start),
          style: bodyStyle,
        ));
      }

      final rawToken = match.group(0)!;
      // 1. Code token
      if (match.group(1) != null) {
        spans.add(TextSpan(
          text: rawToken.substring(1, rawToken.length - 1),
          style: TextStyle(
            fontFamily: 'monospace',
            fontSize: 9.5 * zoom,
            backgroundColor: Colors.black.withValues(alpha: 0.05),
          ),
        ));
      }
      // 2. Escaped dollar
      else if (match.group(2) != null) {
        spans.add(TextSpan(text: r'$', style: bodyStyle));
      }
      // 3 & 4. Inline Math
      else if (match.group(3) != null || match.group(4) != null) {
        final cleanLatex = _cleanMathSource(rawToken);
        spans.add(WidgetSpan(
          alignment: PlaceholderAlignment.middle,
          child: Math.tex(
            cleanLatex,
            mathStyle: MathStyle.text,
            textStyle: bodyStyle,
            onErrorFallback: (_) => Text(
              cleanLatex,
              style: bodyStyle.copyWith(fontStyle: FontStyle.italic),
            ),
          ),
        ));
      }
      // 5. Bold italic
      else if (match.group(5) != null) {
        spans.add(TextSpan(
          text: rawToken.substring(3, rawToken.length - 3),
          style: bodyStyle.copyWith(fontWeight: FontWeight.bold, fontStyle: FontStyle.italic),
        ));
      }
      // 6. Bold
      else if (match.group(6) != null) {
        spans.add(TextSpan(
          text: rawToken.substring(2, rawToken.length - 2),
          style: bodyStyle.copyWith(fontWeight: FontWeight.bold),
        ));
      }
      // 7. Italic
      else if (match.group(7) != null) {
        spans.add(TextSpan(
          text: rawToken.substring(1, rawToken.length - 1),
          style: bodyStyle.copyWith(fontStyle: FontStyle.italic),
        ));
      }

      lastIndex = match.end;
    }

    if (lastIndex < text.length) {
      spans.add(TextSpan(
        text: text.substring(lastIndex),
        style: bodyStyle,
      ));
    }

    return Padding(
      padding: EdgeInsets.only(bottom: 8.0 * zoom),
      child: Text.rich(
        TextSpan(children: spans),
        textAlign: TextAlign.justify,
      ),
    );
  }

  Widget _buildMarkdownTable(String tableText, double zoom) {
    final lines = tableText
        .split('\n')
        .map((l) => l.trim())
        .where((l) => l.startsWith('|') && l.endsWith('|'))
        .toList();

    if (lines.length < 2) {
      return Text(tableText);
    }

    final headerCols = lines[0]
        .split('|')
        .where((c) => c.isNotEmpty)
        .map((c) => c.trim())
        .toList();

    final dataRows = <List<String>>[];
    for (var i = 1; i < lines.length; i++) {
      if (lines[i].contains('---')) continue; // Skip separator line
      final cols = lines[i]
          .split('|')
          .where((c) => c.isNotEmpty)
          .map((c) => c.trim())
          .toList();
      if (cols.isNotEmpty) dataRows.add(cols);
    }

    if (_isIeeeTran) {
      return Padding(
        padding: EdgeInsets.symmetric(vertical: 8.0 * zoom),
        child: Table(
          defaultColumnWidth: const IntrinsicColumnWidth(),
          border: TableBorder(
            top: BorderSide(color: Colors.black, width: 1.0 * zoom),
            bottom: BorderSide(color: Colors.black, width: 1.0 * zoom),
          ),
          defaultVerticalAlignment: TableCellVerticalAlignment.top,
          children: [
            TableRow(
              decoration: BoxDecoration(
                border: Border(
                  bottom: BorderSide(color: Colors.black, width: 0.6 * zoom),
                ),
              ),
              children: headerCols
                  .asMap()
                  .entries
                  .map((entry) => Padding(
                        padding: EdgeInsets.symmetric(horizontal: 4.0 * zoom, vertical: 3.0 * zoom),
                        child: Text(
                          entry.value,
                          textAlign: entry.key == 0 ? TextAlign.left : TextAlign.right,
                          style: TextStyle(
                            fontFamily: _academicFontFamily,
                            fontFamilyFallback: _academicFontFallback,
                            fontSize: 9.0 * zoom,
                            color: Colors.black,
                          ),
                        ),
                      ))
                  .toList(),
            ),
            for (final row in dataRows)
              TableRow(
                children: row
                    .asMap()
                    .entries
                    .map((entry) => Padding(
                          padding: EdgeInsets.symmetric(horizontal: 4.0 * zoom, vertical: 2.0 * zoom),
                          child: Text(
                            entry.value,
                            textAlign: entry.key == 0 ? TextAlign.left : TextAlign.right,
                            style: TextStyle(
                              fontFamily: _academicFontFamily,
                              fontFamilyFallback: _academicFontFallback,
                              fontSize: 9.0 * zoom,
                              color: Colors.black,
                            ),
                          ),
                        ))
                    .toList(),
              ),
          ],
        ),
      );
    }

    return Padding(
      padding: EdgeInsets.symmetric(vertical: 10.0 * zoom),
      child: SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: Table(
          defaultColumnWidth: const IntrinsicColumnWidth(),
          border: TableBorder.all(color: Colors.grey.shade400, width: 0.75 * zoom),
          defaultVerticalAlignment: TableCellVerticalAlignment.middle,
          children: [
            TableRow(
              decoration: BoxDecoration(color: Colors.grey.shade100),
              children: headerCols
                  .map((col) => Padding(
                        padding: EdgeInsets.all(6.0 * zoom),
                        child: Text(
                          col,
                          style: TextStyle(
                            fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                            fontSize: 9.5 * zoom,
                            fontWeight: FontWeight.bold,
                          ),
                        ),
                      ))
                  .toList(),
            ),
            for (final row in dataRows)
              TableRow(
                children: row
                    .map((cell) => Padding(
                          padding: EdgeInsets.all(6.0 * zoom),
                          child: Text(
                            cell,
                            style: TextStyle(
                              fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                              fontSize: 9.0 * zoom,
                            ),
                          ),
                        ))
                    .toList(),
              ),
          ],
        ),
      ),
    );
  }

  Widget _buildListBlock(String listText, double zoom) {
    final items = listText.split('\n').where((l) => l.trim().isNotEmpty).toList();
    return Padding(
      padding: EdgeInsets.only(left: 12.0 * zoom, bottom: 8.0 * zoom),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: items.map((item) {
          final numMatch = RegExp(r'^(\d+\.)\s+').firstMatch(item.trim());
          final bullet = numMatch != null ? '${numMatch.group(1)} ' : '• ';
          final cleanItem = item.trim().replaceFirst(RegExp(r'^[-*]\s+|\d+\.\s+'), '');
          return Padding(
            padding: EdgeInsets.only(bottom: 3.0 * zoom),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  bullet,
                  style: TextStyle(
                    fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                    fontSize: 10.5 * zoom,
                    fontWeight: FontWeight.bold,
                  ),
                ),
                Expanded(
                  child: Text(
                    cleanItem,
                    style: TextStyle(
                      fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                      fontSize: 10.5 * zoom,
                      height: 1.3,
                    ),
                  ),
                ),
              ],
            ),
          );
        }).toList(),
      ),
    );
  }

  Widget _buildChartBlock(String chartText, double zoom) {
    final lines = chartText.replaceAll('```chart', '').replaceAll('```', '').trim().split('\n');
    String title = 'Figure: Quantitative Analysis';
    String ylabel = 'Value';
    List<String> labels = [];
    List<double> values = [];

    for (final rawLine in lines) {
      final line = rawLine.trim();
      if (line.toLowerCase().startsWith('title:')) {
        title = line.substring(6).trim().replaceAll("'", '').replaceAll('"', '');
      } else if (line.toLowerCase().startsWith('ylabel:')) {
        ylabel = line.substring(7).trim().replaceAll("'", '').replaceAll('"', '');
      } else if (line.toLowerCase().startsWith('labels:')) {
        final listStr = line.substring(7).replaceAll('[', '').replaceAll(']', '').trim();
        labels = listStr.split(',').map((e) => e.trim().replaceAll("'", '').replaceAll('"', '')).toList();
      } else if (line.toLowerCase().startsWith('values:')) {
        final listStr = line.substring(7).replaceAll('[', '').replaceAll(']', '').trim();
        values = listStr.split(',').map((e) => double.tryParse(e.trim()) ?? 0.0).toList();
      }
    }

    final maxVal = values.isNotEmpty ? values.reduce((a, b) => a > b ? a : b) : 1.0;
    final effectiveMax = maxVal == 0 ? 1.0 : maxVal;

    return Padding(
      padding: EdgeInsets.symmetric(vertical: 14.0 * zoom),
      child: Center(
        child: Container(
          width: 480.0 * zoom,
          padding: EdgeInsets.all(12.0 * zoom),
          decoration: BoxDecoration(
            color: Colors.white,
            border: Border.all(color: Colors.grey.shade400, width: 0.75 * zoom),
            borderRadius: BorderRadius.circular(4.0),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.center,
            children: [
              Text(
                title,
                style: TextStyle(
                  fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                  fontWeight: FontWeight.bold,
                  fontSize: 10.5 * zoom,
                ),
              ),
              SizedBox(height: 12.0 * zoom),
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceEvenly,
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  for (var i = 0; i < values.length; i++)
                    Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(
                          values[i].toStringAsFixed(1),
                          style: TextStyle(
                            fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                            fontSize: 8.5 * zoom,
                            fontWeight: FontWeight.bold,
                          ),
                        ),
                        SizedBox(height: 4.0 * zoom),
                        Container(
                          width: 32.0 * zoom,
                          height: (values[i] / effectiveMax * 100.0).clamp(10.0, 100.0) * zoom,
                          decoration: BoxDecoration(
                            color: const Color(0xFF0072B2),
                            borderRadius: BorderRadius.vertical(top: Radius.circular(2.0 * zoom)),
                          ),
                        ),
                        SizedBox(height: 6.0 * zoom),
                        Text(
                          i < labels.length ? labels[i] : 'Item ${i + 1}',
                          style: TextStyle(
                            fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                            fontSize: 8.5 * zoom,
                          ),
                        ),
                      ],
                    ),
                ],
              ),
              SizedBox(height: 8.0 * zoom),
              Text(
                ylabel,
                style: TextStyle(
                  fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                  fontStyle: FontStyle.italic,
                  fontSize: 8.5 * zoom,
                  color: Colors.grey.shade700,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildFigureBlock(String figureText, double zoom) {
    final match = RegExp(r'^!\[(.*?)\]\((.*?)\)$').firstMatch(figureText);
    if (match == null) return Text(figureText);
    final caption = match.group(1) ?? 'Figure';
    final src = match.group(2) ?? '';

    var resolvedSrc = src;
    if (!resolvedSrc.startsWith('http://') &&
        !resolvedSrc.startsWith('https://') &&
        !resolvedSrc.contains('base64,') &&
        widget.paper.figures != null) {
      for (final fig in widget.paper.figures!) {
        final dataUri = fig.dataUri;
        if (dataUri != null &&
            dataUri.contains('base64,') &&
            (fig.id == resolvedSrc ||
                fig.figureId == resolvedSrc ||
                'fig_${fig.figureOrder}' == resolvedSrc)) {
          resolvedSrc = dataUri;
          break;
        }
      }
    }

    Widget imageWidget;
    if (resolvedSrc.startsWith('http://') || resolvedSrc.startsWith('https://')) {
      imageWidget = Image.network(
        resolvedSrc,
        fit: BoxFit.contain,
        errorBuilder: (_, __, ___) => _buildPlaceholderFigure(caption, zoom),
      );
    } else if (resolvedSrc.contains('base64,')) {
      try {
        final b64 = resolvedSrc.split('base64,').last.split('#').first.replaceAll(RegExp(r'\s+'), '');
        final bytes = base64Decode(b64);
        imageWidget = Image.memory(
          bytes,
          fit: BoxFit.contain,
          errorBuilder: (_, __, ___) => _buildPlaceholderFigure(caption, zoom),
        );
      } catch (_) {
        imageWidget = _buildPlaceholderFigure(caption, zoom);
      }
    } else if (resolvedSrc.length > 80 && !resolvedSrc.contains(' ') && !resolvedSrc.contains('/')) {
      try {
        final bytes = base64Decode(resolvedSrc.replaceAll(RegExp(r'\s+'), ''));
        imageWidget = Image.memory(
          bytes,
          fit: BoxFit.contain,
          errorBuilder: (_, __, ___) => _buildPlaceholderFigure(caption, zoom),
        );
      } catch (_) {
        imageWidget = _buildPlaceholderFigure(caption, zoom);
      }
    } else {
      imageWidget = _buildPlaceholderFigure(caption, zoom);
    }

    return Padding(
      padding: EdgeInsets.symmetric(vertical: 12.0 * zoom),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.center,
        children: [
          ConstrainedBox(
            constraints: BoxConstraints(
              maxHeight: 280.0 * zoom,
              maxWidth: double.infinity,
            ),
            child: Center(child: imageWidget),
          ),
          SizedBox(height: 6.0 * zoom),
          Text(
            caption,
            textAlign: _isIeeeTran && caption.length > 52 ? TextAlign.justify : TextAlign.center,
            style: TextStyle(
              fontFamily: _academicFontFamily,
              fontFamilyFallback: _academicFontFallback,
              fontStyle: _isIeeeTran ? FontStyle.normal : FontStyle.italic,
              fontSize: (_isIeeeTran ? 10.0 : 9.5) * zoom,
              color: _isIeeeTran ? Colors.black : Colors.grey.shade800,
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildPlaceholderFigure(String caption, double zoom) {
    return Container(
      width: double.infinity,
      height: 120.0 * zoom,
      decoration: BoxDecoration(
        color: Colors.grey.shade100,
        border: Border.all(color: Colors.grey.shade300, width: 1.0 * zoom),
        borderRadius: BorderRadius.circular(4),
      ),
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Icon(Icons.insert_photo_outlined, size: 32 * zoom, color: Colors.grey.shade600),
          SizedBox(height: 4 * zoom),
          Text(
            caption,
            style: TextStyle(
              fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
              fontSize: 9.5 * zoom,
              color: Colors.grey.shade700,
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildReferencesSection(double zoom, {bool isTwoColumn = false}) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (!isTwoColumn) Divider(color: Colors.grey.shade400, thickness: 0.75 * zoom),
        SizedBox(height: (isTwoColumn ? 4 : 8) * zoom),
        if (_isIeeeTran)
          Center(child: _buildSmallCapsHeading('References', zoom))
        else
          Text(
            'REFERENCES',
            style: TextStyle(
              fontFamily: _academicFontFamily,
                    fontFamilyFallback: _academicFontFallback,
              fontSize: (isTwoColumn ? 11.0 : 12.0) * zoom,
              fontWeight: FontWeight.bold,
              color: Colors.black,
              letterSpacing: 0.5,
            ),
          ),
        SizedBox(height: (isTwoColumn ? 6 : 10) * zoom),
        for (var i = 0; i < widget.paper.references.length; i++)
          Padding(
            padding: EdgeInsets.only(bottom: (isTwoColumn ? 4.0 : 6.0) * zoom),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '[${i + 1}] ',
                  style: TextStyle(
                    fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                    fontSize: (isTwoColumn ? 8.5 : 9.5) * zoom,
                    fontWeight: FontWeight.bold,
                  ),
                ),
                Expanded(
                  child: Text(
                    widget.paper.references[i].text,
                    style: TextStyle(
                      fontFamily: _academicFontFamily,
                  fontFamilyFallback: _academicFontFallback,
                      fontSize: (isTwoColumn ? 8.5 : 9.5) * zoom,
                      height: 1.25,
                      color: const Color(0xFF222222),
                    ),
                  ),
                ),
              ],
            ),
          ),
      ],
    );
  }
}
