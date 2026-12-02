import 'dart:convert';

final _sectionIdPattern = RegExp(r'^[a-z][a-z0-9_]{1,39}$');
final _referenceIdPattern = RegExp(r'^[A-Za-z0-9_-]{1,40}$');

class GenerationRequest {
  const GenerationRequest({
    required this.project,
    required this.sourceDraft,
    required this.references,
    required this.preferences,
  });

  final ProjectContextPayload project;
  final String sourceDraft;
  final List<ReferencePayload> references;
  final PaperPreferencesPayload preferences;

  factory GenerationRequest.fromInputs({
    required Map<String, Object?> project,
    required String sourceDraft,
  }) {
    const allowedProjectKeys = {
      'title',
      'research_field',
      'research_question',
      'objectives',
      'claimed_contribution',
      'methodology_status',
      'dataset_or_materials_status',
      'results_status',
      'limitations_status',
      'methodology',
      'dataset_or_materials',
      'results',
      'limitations',
    };
    final context = <String, Object?>{
      for (final entry in project.entries)
        if (allowedProjectKeys.contains(entry.key)) entry.key: entry.value,
    };
    final projectPayload = ProjectContextPayload.fromJson(context);
    final references = _list(project['references'], 'project.references')
        .map((value) => ReferencePayload.fromJson(_map(value, 'reference')))
        .toList(growable: false);
    final rawPrefs = _map(project['preferences'], 'project.preferences');
    const allowedPrefsKeys = {
      'target_word_count',
      'desired_sections',
      'citation_style',
      'page_layout',
      'document_template',
      'authors',
      'affiliations',
      'figures',
      'include_review_notes_appendix',
      'include_index_terms',
      'preprint_overlay',
      'publication_statements',
    };
    final filteredPrefs = <String, Object?>{
      for (final entry in rawPrefs.entries)
        if (allowedPrefsKeys.contains(entry.key)) entry.key: entry.value,
    };
    final preferences = PaperPreferencesPayload.fromJson(filteredPrefs);
    if (sourceDraft.trim().isEmpty || sourceDraft.length > 50000) {
      throw const FormatException('Source draft must contain 1–50,000 characters.');
    }
    if (references.length > 50) {
      throw const FormatException('There can be no more than 50 references.');
    }
    return GenerationRequest(
      project: projectPayload,
      sourceDraft: sourceDraft,
      references: references,
      preferences: preferences,
    );
  }

  Map<String, Object?> toJson() => {
    'schema_version': 1,
    'project': project.toJson(),
    'source_draft': sourceDraft,
    'references': references.map((reference) => reference.toJson()).toList(),
    'preferences': preferences.toJson(),
  };

  String encode() => jsonEncode(toJson());
}

class ProjectContextPayload {
  const ProjectContextPayload({
    required this.title,
    required this.researchField,
    required this.researchQuestion,
    required this.objectives,
    required this.claimedContribution,
    required this.methodologyStatus,
    required this.methodology,
    required this.datasetOrMaterialsStatus,
    required this.datasetOrMaterials,
    required this.resultsStatus,
    required this.results,
    required this.limitationsStatus,
    required this.limitations,
  });

  final String title;
  final String researchField;
  final String researchQuestion;
  final List<String> objectives;
  final String claimedContribution;
  final String methodologyStatus;
  final String? methodology;
  final String datasetOrMaterialsStatus;
  final String? datasetOrMaterials;
  final String resultsStatus;
  final String? results;
  final String limitationsStatus;
  final String? limitations;

  factory ProjectContextPayload.fromJson(Map<String, Object?> json) {
    _requireKeys(json, const {
      'title',
      'research_field',
      'research_question',
      'objectives',
      'claimed_contribution',
      'methodology_status',
      'dataset_or_materials_status',
      'results_status',
      'limitations_status',
    },
    'project',
    optional: const {
      'methodology',
      'dataset_or_materials',
      'results',
      'limitations',
    },
    );
    final objectives = _list(json['objectives'], 'objectives')
        .map((value) => _string(value, 'objective'))
        .toList(growable: false);
    if (objectives.isEmpty || objectives.length > 20) {
      throw const FormatException('Add 1–20 objectives.');
    }
    for (final objective in objectives) {
      if (objective.trim().isEmpty || objective.length > 1000) {
        throw const FormatException('Each objective must contain 1–1,000 characters.');
      }
    }
    final payload = ProjectContextPayload(
      title: _boundedString(json['title'], 'title', 1, 300),
      researchField: _boundedString(json['research_field'], 'research_field', 1, 200),
      researchQuestion: _boundedString(json['research_question'], 'research_question', 1, 4000),
      objectives: objectives,
      claimedContribution: _boundedString(json['claimed_contribution'], 'claimed_contribution', 0, 4000),
      methodologyStatus: _enumValue(json['methodology_status'], 'methodology_status', const [
        'provided', 'not_available', 'not_applicable', 'unknown',
      ]),
      methodology: _optionalBoundedString(json['methodology'], 'methodology', 12000),
      datasetOrMaterialsStatus: _enumValue(json['dataset_or_materials_status'], 'dataset_or_materials_status', const [
        'provided', 'not_available', 'not_applicable', 'unknown',
      ]),
      datasetOrMaterials: _optionalBoundedString(json['dataset_or_materials'], 'dataset_or_materials', 8000),
      resultsStatus: _enumValue(json['results_status'], 'results_status', const [
        'provided', 'not_collected', 'not_available', 'not_applicable', 'unknown',
      ]),
      results: _optionalBoundedString(json['results'], 'results', 12000),
      limitationsStatus: _enumValue(json['limitations_status'], 'limitations_status', const [
        'provided', 'not_identified', 'not_available', 'not_applicable', 'unknown',
      ]),
      limitations: _optionalBoundedString(json['limitations'], 'limitations', 8000),
    );
    for (final pair in [
      (payload.methodologyStatus, payload.methodology, 'methodology'),
      (payload.datasetOrMaterialsStatus, payload.datasetOrMaterials, 'dataset_or_materials'),
      (payload.resultsStatus, payload.results, 'results'),
      (payload.limitationsStatus, payload.limitations, 'limitations'),
    ]) {
      if (pair.$1 == 'provided' && (pair.$2 == null || pair.$2!.trim().isEmpty)) {
        throw FormatException('${pair.$3} is required when its status is provided.');
      }
    }
    return payload;
  }

  Map<String, Object?> toJson() => {
    'title': title,
    'research_field': researchField,
    'research_question': researchQuestion,
    'objectives': objectives,
    'claimed_contribution': claimedContribution,
    'methodology_status': methodologyStatus,
    if (methodology != null) 'methodology': methodology,
    'dataset_or_materials_status': datasetOrMaterialsStatus,
    if (datasetOrMaterials != null) 'dataset_or_materials': datasetOrMaterials,
    'results_status': resultsStatus,
    if (results != null) 'results': results,
    'limitations_status': limitationsStatus,
    if (limitations != null) 'limitations': limitations,
  };
}

class ReferencePayload {
  const ReferencePayload({
    required this.id,
    required this.text,
    this.rawText,
    this.authors,
    this.year,
    this.title,
    this.venue,
    this.volume,
    this.issue,
    this.pages,
    this.publisher,
    this.doi,
    this.url,
    this.isbnOrIssn,
    this.accessDate,
    this.publicationType,
    this.provenance,
    this.verificationStatus,
    this.citationNumber,
    this.citationLocations,
    this.isCited,
    this.reviewWarning,
  });

  final String id;
  final String text;
  final String? rawText;
  final List<String>? authors;
  final int? year;
  final String? title;
  final String? venue;
  final String? volume;
  final String? issue;
  final String? pages;
  final String? publisher;
  final String? doi;
  final String? url;
  final String? isbnOrIssn;
  final String? accessDate;
  final String? publicationType;
  final String? provenance;
  final String? verificationStatus;
  final int? citationNumber;
  final List<String>? citationLocations;
  final bool? isCited;
  final String? reviewWarning;

  factory ReferencePayload.fromJson(Map<String, Object?> json) {
    _requireKeys(
      json,
      const {'id', 'text'},
      'reference',
      optional: const {
        'raw_text',
        'authors',
        'year',
        'title',
        'venue',
        'volume',
        'issue',
        'pages',
        'publisher',
        'doi',
        'url',
        'isbn_or_issn',
        'access_date',
        'publication_type',
        'provenance',
        'verification_status',
        'citation_number',
        'citation_locations',
        'is_cited',
        'review_warning',
      },
    );
    final id = _boundedString(json['id'], 'reference.id', 1, 40);
    if (!_referenceIdPattern.hasMatch(id)) {
      throw const FormatException('Reference IDs may use letters, numbers, underscores, and hyphens.');
    }
    return ReferencePayload(
      id: id,
      text: _boundedString(json['text'], 'reference.text', 1, 2000),
      rawText: json['raw_text'] as String?,
      authors: (json['authors'] as List?)?.map((e) => e.toString()).toList(),
      year: json['year'] as int?,
      title: json['title'] as String?,
      venue: json['venue'] as String?,
      volume: json['volume'] as String?,
      issue: json['issue'] as String?,
      pages: json['pages'] as String?,
      publisher: json['publisher'] as String?,
      doi: json['doi'] as String?,
      url: json['url'] as String?,
      isbnOrIssn: json['isbn_or_issn'] as String?,
      accessDate: json['access_date'] as String?,
      publicationType: json['publication_type'] as String?,
      provenance: json['provenance'] as String?,
      verificationStatus: json['verification_status'] as String?,
      citationNumber: json['citation_number'] as int?,
      citationLocations: (json['citation_locations'] as List?)?.map((e) => e.toString()).toList(),
      isCited: json['is_cited'] as bool?,
      reviewWarning: json['review_warning'] as String?,
    );
  }

  ReferencePayload copyWith({
    String? id,
    String? text,
    String? rawText,
    List<String>? authors,
    int? year,
    String? title,
    String? venue,
    String? volume,
    String? issue,
    String? pages,
    String? publisher,
    String? doi,
    String? url,
    String? isbnOrIssn,
    String? accessDate,
    String? publicationType,
    String? provenance,
    String? verificationStatus,
    int? citationNumber,
    List<String>? citationLocations,
    bool? isCited,
    String? reviewWarning,
  }) {
    return ReferencePayload(
      id: id ?? this.id,
      text: text ?? this.text,
      rawText: rawText ?? this.rawText,
      authors: authors ?? this.authors,
      year: year ?? this.year,
      title: title ?? this.title,
      venue: venue ?? this.venue,
      volume: volume ?? this.volume,
      issue: issue ?? this.issue,
      pages: pages ?? this.pages,
      publisher: publisher ?? this.publisher,
      doi: doi ?? this.doi,
      url: url ?? this.url,
      isbnOrIssn: isbnOrIssn ?? this.isbnOrIssn,
      accessDate: accessDate ?? this.accessDate,
      publicationType: publicationType ?? this.publicationType,
      provenance: provenance ?? this.provenance,
      verificationStatus: verificationStatus ?? this.verificationStatus,
      citationNumber: citationNumber ?? this.citationNumber,
      citationLocations: citationLocations ?? this.citationLocations,
      isCited: isCited ?? this.isCited,
      reviewWarning: reviewWarning ?? this.reviewWarning,
    );
  }

  Map<String, Object?> toJson() => {
    'id': id,
    'text': text,
    if (rawText != null) 'raw_text': rawText,
    if (authors != null) 'authors': authors,
    if (year != null) 'year': year,
    if (title != null) 'title': title,
    if (venue != null) 'venue': venue,
    if (volume != null) 'volume': volume,
    if (issue != null) 'issue': issue,
    if (pages != null) 'pages': pages,
    if (publisher != null) 'publisher': publisher,
    if (doi != null) 'doi': doi,
    if (url != null) 'url': url,
    if (isbnOrIssn != null) 'isbn_or_issn': isbnOrIssn,
    if (accessDate != null) 'access_date': accessDate,
    if (publicationType != null) 'publication_type': publicationType,
    if (provenance != null) 'provenance': provenance,
    if (verificationStatus != null) 'verification_status': verificationStatus,
    if (citationNumber != null) 'citation_number': citationNumber,
    if (citationLocations != null) 'citation_locations': citationLocations,
    if (isCited != null) 'is_cited': isCited,
    if (reviewWarning != null) 'review_warning': reviewWarning,
  };
}

class AuthorAffiliationPayload {
  const AuthorAffiliationPayload({
    required this.id,
    this.department,
    required this.institution,
    this.city,
    this.state,
    this.country,
  });

  final String id;
  final String? department;
  final String institution;
  final String? city;
  final String? state;
  final String? country;

  AuthorAffiliationPayload copyWith({
    String? id,
    String? department,
    String? institution,
    String? city,
    String? state,
    String? country,
  }) {
    return AuthorAffiliationPayload(
      id: id ?? this.id,
      department: department ?? this.department,
      institution: institution ?? this.institution,
      city: city ?? this.city,
      state: state ?? this.state,
      country: country ?? this.country,
    );
  }

  factory AuthorAffiliationPayload.fromJson(Map<String, Object?> json) {
    return AuthorAffiliationPayload(
      id: _boundedString(json['id'], 'affiliation.id', 1, 50),
      department: _optionalBoundedString(json['department'], 'affiliation.department', 300),
      institution: _boundedString(json['institution'], 'affiliation.institution', 1, 300),
      city: _optionalBoundedString(json['city'], 'affiliation.city', 150),
      state: _optionalBoundedString(json['state'], 'affiliation.state', 150),
      country: _optionalBoundedString(json['country'], 'affiliation.country', 150),
    );
  }

  Map<String, Object?> toJson() => {
    'id': id,
    if (department != null) 'department': department,
    'institution': institution,
    if (city != null) 'city': city,
    if (state != null) 'state': state,
    if (country != null) 'country': country,
  };
}

class AuthorMetadataPayload {
  const AuthorMetadataPayload({
    this.id,
    required this.name,
    this.order = 1,
    this.affiliationIds = const [],
    this.email,
    this.orcid,
    this.roleOrTitle,
    this.isCorresponding = false,
    this.fundingAcknowledgment,
    this.authorFootnote,
  });

  final String? id;
  final String name;
  final int order;
  final List<String> affiliationIds;
  final String? email;
  final String? orcid;
  final String? roleOrTitle;
  final bool isCorresponding;
  final String? fundingAcknowledgment;
  final String? authorFootnote;

  String get effectiveId {
    final cleanId = id?.trim();
    if (cleanId != null && cleanId.isNotEmpty) {
      return cleanId;
    }
    return 'author_${order}_${name.replaceAll(RegExp(r'\s+'), '_').toLowerCase()}';
  }

  AuthorMetadataPayload copyWith({
    String? id,
    String? name,
    int? order,
    List<String>? affiliationIds,
    String? email,
    String? orcid,
    String? roleOrTitle,
    bool? isCorresponding,
    String? fundingAcknowledgment,
    String? authorFootnote,
  }) {
    return AuthorMetadataPayload(
      id: id ?? this.id,
      name: name ?? this.name,
      order: order ?? this.order,
      affiliationIds: affiliationIds ?? this.affiliationIds,
      email: email ?? this.email,
      orcid: orcid ?? this.orcid,
      roleOrTitle: roleOrTitle ?? this.roleOrTitle,
      isCorresponding: isCorresponding ?? this.isCorresponding,
      fundingAcknowledgment: fundingAcknowledgment ?? this.fundingAcknowledgment,
      authorFootnote: authorFootnote ?? this.authorFootnote,
    );
  }

  factory AuthorMetadataPayload.fromJson(Map<String, Object?> json) {
    return AuthorMetadataPayload(
      id: _optionalBoundedString(json['id'], 'author.id', 50),
      name: _boundedString(json['name'], 'author.name', 1, 150),
      order: json['order'] != null ? _integer(json['order'], 'author.order') : 1,
      affiliationIds: json['affiliation_ids'] != null
          ? _list(json['affiliation_ids'], 'author.affiliation_ids')
              .map((e) => _boundedString(e, 'affiliation_id', 1, 50))
              .toList(growable: false)
          : const [],
      email: _optionalBoundedString(json['email'], 'author.email', 150),
      orcid: _optionalBoundedString(json['orcid'], 'author.orcid', 50),
      roleOrTitle: _optionalBoundedString(json['role_or_title'], 'author.role_or_title', 150),
      isCorresponding: json['is_corresponding'] == true,
      fundingAcknowledgment: _optionalBoundedString(
        json['funding_acknowledgment'],
        'author.funding_acknowledgment',
        500,
      ),
      authorFootnote: _optionalBoundedString(
        json['author_footnote'],
        'author.author_footnote',
        500,
      ),
    );
  }

  Map<String, Object?> toJson() => {
    if (id != null) 'id': id,
    'name': name,
    'order': order,
    'affiliation_ids': affiliationIds,
    if (email != null) 'email': email,
    if (orcid != null) 'orcid': orcid,
    if (roleOrTitle != null) 'role_or_title': roleOrTitle,
    'is_corresponding': isCorresponding,
    if (fundingAcknowledgment != null) 'funding_acknowledgment': fundingAcknowledgment,
    if (authorFootnote != null) 'author_footnote': authorFootnote,
  };
}

class PreprintOverlayPayload {
  const PreprintOverlayPayload({
    this.enabled = false,
    this.arxivId,
    this.version,
    this.subjectClassification,
    this.submissionDate,
  });

  final bool enabled;
  final String? arxivId;
  final String? version;
  final String? subjectClassification;
  final String? submissionDate;

  factory PreprintOverlayPayload.fromJson(Map<String, Object?> json) {
    return PreprintOverlayPayload(
      enabled: json['enabled'] == true,
      arxivId: _optionalBoundedString(json['arxiv_id'], 'preprint_overlay.arxiv_id', 100),
      version: _optionalBoundedString(json['version'], 'preprint_overlay.version', 20),
      subjectClassification: _optionalBoundedString(
        json['subject_classification'],
        'preprint_overlay.subject_classification',
        100,
      ),
      submissionDate: _optionalBoundedString(
        json['submission_date'],
        'preprint_overlay.submission_date',
        100,
      ),
    );
  }

  Map<String, Object?> toJson() => {
    'enabled': enabled,
    if (arxivId != null) 'arxiv_id': arxivId,
    if (version != null) 'version': version,
    if (subjectClassification != null) 'subject_classification': subjectClassification,
    if (submissionDate != null) 'submission_date': submissionDate,
  };
}

class PublicationStatementsPayload {
  const PublicationStatementsPayload({
    this.dataAvailability,
    this.supplementaryMaterial,
    this.funding,
    this.conflictOfInterest,
    this.acknowledgments,
  });

  final String? dataAvailability;
  final String? supplementaryMaterial;
  final String? funding;
  final String? conflictOfInterest;
  final String? acknowledgments;

  factory PublicationStatementsPayload.fromJson(Map<String, Object?> json) {
    return PublicationStatementsPayload(
      dataAvailability: _optionalBoundedString(
        json['data_availability'],
        'publication_statements.data_availability',
        4000,
      ),
      supplementaryMaterial: _optionalBoundedString(
        json['supplementary_material'],
        'publication_statements.supplementary_material',
        4000,
      ),
      funding: _optionalBoundedString(
        json['funding'],
        'publication_statements.funding',
        4000,
      ),
      conflictOfInterest: _optionalBoundedString(
        json['conflict_of_interest'],
        'publication_statements.conflict_of_interest',
        4000,
      ),
      acknowledgments: _optionalBoundedString(
        json['acknowledgments'],
        'publication_statements.acknowledgments',
        4000,
      ),
    );
  }

  Map<String, Object?> toJson() => {
    if (dataAvailability != null) 'data_availability': dataAvailability,
    if (supplementaryMaterial != null) 'supplementary_material': supplementaryMaterial,
    if (funding != null) 'funding': funding,
    if (conflictOfInterest != null) 'conflict_of_interest': conflictOfInterest,
    if (acknowledgments != null) 'acknowledgments': acknowledgments,
  };
}

/// Calculate the row/column distribution of author blocks across any number of authors.
List<int> calculateIeeeAuthorGrid(int authorCount) {
  if (authorCount <= 0) return const [];
  if (authorCount == 1) return const [1];
  if (authorCount == 2) return const [2];
  if (authorCount == 3) return const [3];
  if (authorCount == 4) return const [2, 2];
  if (authorCount == 5) return const [3, 2];
  if (authorCount == 6) return const [3, 3];
  if (authorCount == 7) return const [4, 3];
  if (authorCount == 8) return const [4, 4];
  if (authorCount == 9) return const [3, 3, 3];
  if (authorCount == 10) return const [4, 3, 3];

  final rows = <int>[];
  var remaining = authorCount;
  while (remaining > 0) {
    final chunk = remaining >= 4 && (remaining % 3 != 0 || remaining == 4) ? 4 : (remaining >= 3 ? 3 : remaining);
    rows.add(chunk);
    remaining -= chunk;
  }
  return rows;
}

/// Convert an ASCII number string or comma-separated numbers (e.g. "1,2") into unicode superscript digits ("¹,²").
String toSuperscriptDigits(String input) {
  final buffer = StringBuffer();
  for (final rune in input.runes) {
    final char = String.fromCharCode(rune);
    switch (char) {
      case '0':
        buffer.write('\u2070');
        break;
      case '1':
        buffer.write('\u00B9');
        break;
      case '2':
        buffer.write('\u00B2');
        break;
      case '3':
        buffer.write('\u00B3');
        break;
      case '4':
        buffer.write('\u2074');
        break;
      case '5':
        buffer.write('\u2075');
        break;
      case '6':
        buffer.write('\u2076');
        break;
      case '7':
        buffer.write('\u2077');
        break;
      case '8':
        buffer.write('\u2078');
        break;
      case '9':
        buffer.write('\u2079');
        break;
      case ',':
        buffer.write(',');
        break;
      case '*':
        buffer.write('*');
        break;
      default:
        buffer.write(char);
    }
  }
  return buffer.toString();
}

class StructuredFigurePayload {
  const StructuredFigurePayload({
    required this.id,
    required this.filename,
    required this.caption,
    this.storageKey,
    this.dataUri,
    this.width = 0,
    this.height = 0,
    this.mimeType = 'image/png',
    this.title,
    this.description,
    this.category = 'other',
    this.relatedSection,
    this.targetAnchor,
    this.placementRationale,
    this.preferredPlacement = 'after_paragraph',
    this.columnSpan = 'column_width',
    this.figureOrder = 1,
    this.referencedInText = false,
    this.placementStatus = 'unplaced',
    this.figureId,
    this.assetId,
    this.originalFilename,
    this.imageDimensions,
    this.originalAssetReference,
    this.figureType,
    this.altText,
    this.relatedSectionId,
    this.placementAnchorId,
    this.preferredWidth,
    this.placementPriority = 'medium',
    this.readingOrder,
    this.figureGroupId,
    this.panelLabel,
    this.sourceProvenance = 'user_upload',
    this.approvalStatus = 'pending',
    this.analysisConfidence,
    this.qualityWarnings,
  });

  final String id;
  final String filename;
  final String caption;
  final String? storageKey;
  final String? dataUri;
  final int width;
  final int height;
  final String mimeType;
  final String? title;
  final String? description;
  final String category;
  final String? relatedSection;
  final String? targetAnchor;
  final String? placementRationale;
  final String preferredPlacement;
  final String columnSpan;
  final int figureOrder;
  final bool referencedInText;
  final String placementStatus;
  final String? figureId;
  final String? assetId;
  final String? originalFilename;
  final Map<String, int>? imageDimensions;
  final String? originalAssetReference;
  final String? figureType;
  final String? altText;
  final String? relatedSectionId;
  final String? placementAnchorId;
  final String? preferredWidth;
  final String placementPriority;
  final int? readingOrder;
  final String? figureGroupId;
  final String? panelLabel;
  final String sourceProvenance;
  final String approvalStatus;
  final double? analysisConfidence;
  final List<String>? qualityWarnings;

  factory StructuredFigurePayload.fromJson(Map<String, Object?> json) {
    _requireKeys(
      json,
      const {'id', 'filename', 'caption'},
      'StructuredFigure',
      optional: const {
        'storage_key',
        'data_uri',
        'width',
        'height',
        'mime_type',
        'title',
        'description',
        'category',
        'related_section',
        'target_anchor',
        'placement_rationale',
        'preferred_placement',
        'column_span',
        'figure_order',
        'referenced_in_text',
        'placement_status',
        'figure_id',
        'asset_id',
        'original_filename',
        'image_dimensions',
        'original_asset_reference',
        'figure_type',
        'alt_text',
        'related_section_id',
        'placement_anchor_id',
        'preferred_width',
        'placement_priority',
        'reading_order',
        'figure_group_id',
        'panel_label',
        'source_provenance',
        'approval_status',
        'analysis_confidence',
        'quality_warnings',
      },
    );
    return StructuredFigurePayload(
      id: _boundedString(json['id'], 'id', 1, 50),
      filename: _boundedString(json['filename'], 'filename', 1, 255),
      caption: _boundedString(json['caption'], 'caption', 1, 1000),
      storageKey: json['storage_key'] != null
          ? _boundedString(json['storage_key'], 'storage_key', 0, 500)
          : null,
      dataUri: json['data_uri'] != null
          ? _boundedString(json['data_uri'], 'data_uri', 0, 15000000)
          : null,
      width: json['width'] != null ? _integer(json['width'], 'width') : 0,
      height: json['height'] != null ? _integer(json['height'], 'height') : 0,
      mimeType: json['mime_type'] != null
          ? _boundedString(json['mime_type'], 'mime_type', 1, 100)
          : 'image/png',
      title: json['title'] != null ? _boundedString(json['title'], 'title', 0, 200) : null,
      description: json['description'] != null
          ? _boundedString(json['description'], 'description', 0, 2000)
          : null,
      category: json['category'] != null
          ? _enumValue(json['category'], 'category', const [
              'flowchart',
              'architecture_diagram',
              'screenshot',
              'graph',
              'photograph',
              'experimental_result',
              'table_image',
              'other',
            ])
          : 'other',
      relatedSection: json['related_section'] != null
          ? _boundedString(json['related_section'], 'related_section', 0, 100)
          : null,
      targetAnchor: json['target_anchor'] != null
          ? _boundedString(json['target_anchor'], 'target_anchor', 0, 300)
          : null,
      placementRationale: json['placement_rationale'] != null
          ? _boundedString(json['placement_rationale'], 'placement_rationale', 0, 1000)
          : null,
      preferredPlacement: json['preferred_placement'] != null
          ? _enumValue(json['preferred_placement'], 'preferred_placement', const [
              'after_paragraph',
              'top_of_column',
              'bottom_of_column',
              'inline',
            ])
          : 'after_paragraph',
      columnSpan: json['column_span'] != null
          ? _enumValue(json['column_span'], 'column_span', const [
              'column_width',
              'full_width',
            ])
          : 'column_width',
      figureOrder: json['figure_order'] != null
          ? _integer(json['figure_order'], 'figure_order')
          : 1,
      referencedInText: json['referenced_in_text'] == true,
      placementStatus: json['placement_status'] != null
          ? _enumValue(json['placement_status'], 'placement_status', const [
              'assigned',
              'approved',
              'suggested',
              'rejected',
              'unplaced',
              'omitted',
            ])
          : 'unplaced',
      figureId: json['figure_id']?.toString(),
      assetId: json['asset_id']?.toString(),
      originalFilename: json['original_filename']?.toString(),
      imageDimensions: json['image_dimensions'] is Map
          ? (json['image_dimensions'] as Map).map(
              (k, v) => MapEntry(k.toString(), (v as num).toInt()),
            )
          : null,
      originalAssetReference: json['original_asset_reference']?.toString(),
      figureType: json['figure_type']?.toString(),
      altText: json['alt_text']?.toString(),
      relatedSectionId: json['related_section_id']?.toString(),
      placementAnchorId: json['placement_anchor_id']?.toString(),
      preferredWidth: json['preferred_width']?.toString(),
      placementPriority: json['placement_priority']?.toString() ?? 'medium',
      readingOrder: (json['reading_order'] as num?)?.toInt(),
      figureGroupId: json['figure_group_id']?.toString(),
      panelLabel: json['panel_label']?.toString(),
      sourceProvenance: json['source_provenance']?.toString() ?? 'user_upload',
      approvalStatus: json['approval_status']?.toString() ?? 'pending',
      analysisConfidence: (json['analysis_confidence'] as num?)?.toDouble(),
      qualityWarnings: json['quality_warnings'] is List
          ? (json['quality_warnings'] as List).map((e) => e.toString()).toList()
          : null,
    );
  }

  Map<String, Object?> toJson() => {
    'id': id,
    'filename': filename,
    'caption': caption,
    if (storageKey != null) 'storage_key': storageKey,
    if (dataUri != null) 'data_uri': dataUri,
    'width': width,
    'height': height,
    'mime_type': mimeType,
    if (title != null) 'title': title,
    if (description != null) 'description': description,
    'category': category,
    if (relatedSection != null) 'related_section': relatedSection,
    if (targetAnchor != null) 'target_anchor': targetAnchor,
    if (placementRationale != null) 'placement_rationale': placementRationale,
    'preferred_placement': preferredPlacement,
    'column_span': columnSpan,
    'figure_order': figureOrder,
    'referenced_in_text': referencedInText,
    'placement_status': placementStatus,
    if (figureId != null) 'figure_id': figureId,
    if (assetId != null) 'asset_id': assetId,
    if (originalFilename != null) 'original_filename': originalFilename,
    if (imageDimensions != null) 'image_dimensions': imageDimensions,
    if (originalAssetReference != null) 'original_asset_reference': originalAssetReference,
    if (figureType != null) 'figure_type': figureType,
    if (altText != null) 'alt_text': altText,
    if (relatedSectionId != null) 'related_section_id': relatedSectionId,
    if (placementAnchorId != null) 'placement_anchor_id': placementAnchorId,
    if (preferredWidth != null) 'preferred_width': preferredWidth,
    'placement_priority': placementPriority,
    if (readingOrder != null) 'reading_order': readingOrder,
    if (figureGroupId != null) 'figure_group_id': figureGroupId,
    if (panelLabel != null) 'panel_label': panelLabel,
    'source_provenance': sourceProvenance,
    'approval_status': approvalStatus,
    if (analysisConfidence != null) 'analysis_confidence': analysisConfidence,
    if (qualityWarnings != null) 'quality_warnings': qualityWarnings,
  };
}

class PaperPreferencesPayload {
  const PaperPreferencesPayload({
    required this.targetWordCount,
    required this.desiredSections,
    required this.citationStyle,
    this.pageLayout = 'single_column',
    this.documentTemplate = 'default',
    this.authors,
    this.affiliations,
    this.figures,
    this.includeReviewNotesAppendix = false,
    this.includeIndexTerms,
    this.preprintOverlay,
    this.publicationStatements,
  });

  final int targetWordCount;
  final List<String> desiredSections;
  final String citationStyle;
  final String pageLayout;
  final String documentTemplate;
  final List<AuthorMetadataPayload>? authors;
  final List<AuthorAffiliationPayload>? affiliations;
  final List<StructuredFigurePayload>? figures;
  final bool includeReviewNotesAppendix;
  final bool? includeIndexTerms;
  final PreprintOverlayPayload? preprintOverlay;
  final PublicationStatementsPayload? publicationStatements;

  factory PaperPreferencesPayload.fromJson(Map<String, Object?> json) {
    _requireKeys(
      json,
      const {
        'target_word_count',
        'desired_sections',
        'citation_style',
      },
      'preferences',
      optional: const {
        'page_layout',
        'document_template',
        'authors',
        'affiliations',
        'figures',
        'include_review_notes_appendix',
        'include_index_terms',
        'preprint_overlay',
        'publication_statements',
      },
    );
    final wordCount = _integer(json['target_word_count'], 'target_word_count');
    if (wordCount < 500 || wordCount > 8000) {
      throw const FormatException('Target word count must be between 500 and 8,000.');
    }
    final sections = _list(json['desired_sections'], 'desired_sections')
        .map((value) => _string(value, 'desired section'))
        .toList(growable: false);
    if (sections.length > 15 || sections.toSet().length != sections.length ||
        sections.any((section) => !_sectionIdPattern.hasMatch(section))) {
      throw const FormatException('Choose up to 15 unique valid section IDs.');
    }
    final rawAuthors = json['authors'];
    final authors = rawAuthors != null
        ? _list(rawAuthors, 'preferences.authors')
            .map((v) => AuthorMetadataPayload.fromJson(_map(v, 'author')))
            .toList(growable: false)
        : null;
    final rawAffiliations = json['affiliations'];
    final affiliations = rawAffiliations != null
        ? _list(rawAffiliations, 'preferences.affiliations')
            .map((v) => AuthorAffiliationPayload.fromJson(_map(v, 'affiliation')))
            .toList(growable: false)
        : null;
    final rawFigures = json['figures'];
    final figures = rawFigures != null
        ? _list(rawFigures, 'preferences.figures')
            .map((v) => StructuredFigurePayload.fromJson(_map(v, 'figure')))
            .toList(growable: false)
        : null;
    return PaperPreferencesPayload(
      targetWordCount: wordCount,
      desiredSections: sections,
      citationStyle: _enumValue(json['citation_style'], 'citation_style', const [
        'user_supplied', 'apa_7', 'ieee', 'other',
      ]),
      pageLayout: json['page_layout'] != null
          ? _enumValue(json['page_layout'], 'preferences.page_layout', const [
              'single_column',
              'two_column_academic',
            ])
          : 'single_column',
      documentTemplate: json['document_template'] is String
          ? (json['document_template'] as String)
          : 'default',
      authors: authors,
      affiliations: affiliations,
      figures: figures,
      includeReviewNotesAppendix: json['include_review_notes_appendix'] == true,
      includeIndexTerms: json['include_index_terms'] is bool
          ? (json['include_index_terms'] as bool)
          : null,
      preprintOverlay: json['preprint_overlay'] is Map
          ? PreprintOverlayPayload.fromJson(Map<String, Object?>.from(json['preprint_overlay'] as Map))
          : null,
      publicationStatements: json['publication_statements'] is Map
          ? PublicationStatementsPayload.fromJson(
              Map<String, Object?>.from(json['publication_statements'] as Map),
            )
          : null,
    );
  }

  Map<String, Object?> toJson() => {
    'target_word_count': targetWordCount,
    'desired_sections': desiredSections,
    'citation_style': citationStyle,
    'page_layout': pageLayout,
    'document_template': documentTemplate,
    if (includeReviewNotesAppendix) 'include_review_notes_appendix': true,
    if (includeIndexTerms != null) 'include_index_terms': includeIndexTerms,
    if (preprintOverlay != null) 'preprint_overlay': preprintOverlay!.toJson(),
    if (publicationStatements != null) 'publication_statements': publicationStatements!.toJson(),
    if (authors != null) 'authors': authors!.map((a) => a.toJson()).toList(),
    if (affiliations != null) 'affiliations': affiliations!.map((a) => a.toJson()).toList(),
    if (figures != null) 'figures': figures!.map((f) => f.toJson()).toList(),
  };
}

class GenerationResponse {
  const GenerationResponse({
    required this.generationId,
    required this.paper,
    required this.reviewWarnings,
    required this.meta,
  });

  final String generationId;
  final PaperDraftPayload paper;
  final List<ReviewWarningPayload> reviewWarnings;
  final GenerationMetaPayload meta;

  factory GenerationResponse.fromJson(Map<String, Object?> json) {
    _requireKeys(json, const {
      'schema_version', 'generation_id', 'paper', 'review_warnings', 'meta',
    }, 'generation response');
    if (_integer(json['schema_version'], 'schema_version') != 1) {
      throw const FormatException('Unsupported generation response schema version.');
    }
    final id = _string(json['generation_id'], 'generation_id');
    if (!RegExp(r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-8][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$').hasMatch(id)) {
      throw const FormatException('generation_id must be a UUID.');
    }
    final paper = PaperDraftPayload.fromJson(_map(json['paper'], 'paper'));
    final warnings = _list(json['review_warnings'], 'review_warnings')
        .map((value) => ReviewWarningPayload.fromJson(_map(value, 'review warning')))
        .toList(growable: false);
    if (warnings.length > 100 || !_sameWarnings(warnings, paper.reviewWarnings)) {
      throw const FormatException('Response warnings must match the warnings on the paper.');
    }
    return GenerationResponse(
      generationId: id,
      paper: paper,
      reviewWarnings: warnings,
      meta: GenerationMetaPayload.fromJson(_map(json['meta'], 'meta')),
    );
  }

  Map<String, Object?> toJson() => {
    'schema_version': 1,
    'generation_id': generationId,
    'paper': paper.toJson(),
    'review_warnings': reviewWarnings.map((warning) => warning.toJson()).toList(),
    'meta': meta.toJson(),
  };
}

class PaperDraftPayload {
  const PaperDraftPayload({
    required this.schemaVersion,
    required this.title,
    required this.abstractText,
    required this.keywords,
    required this.sections,
    required this.references,
    required this.reviewWarnings,
    this.pageLayout = 'single_column',
    this.authorInfo,
    this.affiliation,
    this.documentTemplate = 'default',
    this.authors,
    this.affiliations,
    this.figures,
    this.includeReviewNotesAppendix = false,
    this.includeIndexTerms,
    this.preprintOverlay,
    this.publicationStatements,
  });

  final int schemaVersion;
  final String title;
  final String abstractText;
  final List<String> keywords;
  final List<PaperSectionPayload> sections;
  final List<ReferencePayload> references;
  final List<ReviewWarningPayload> reviewWarnings;
  final String pageLayout;
  final String? authorInfo;
  final String? affiliation;
  final String documentTemplate;
  final List<AuthorMetadataPayload>? authors;
  final List<AuthorAffiliationPayload>? affiliations;
  final List<StructuredFigurePayload>? figures;
  final bool includeReviewNotesAppendix;
  final bool? includeIndexTerms;
  final PreprintOverlayPayload? preprintOverlay;
  final PublicationStatementsPayload? publicationStatements;

  factory PaperDraftPayload.fromJson(Map<String, Object?> json) {
    _requireKeys(
      json,
      const {
        'schema_version',
        'title',
        'abstract',
        'keywords',
        'sections',
        'references',
        'review_warnings',
      },
      'paper',
      optional: const {
        'page_layout',
        'author_info',
        'affiliation',
        'document_template',
        'authors',
        'affiliations',
        'figures',
        'include_review_notes_appendix',
        'include_index_terms',
        'preprint_overlay',
        'publication_statements',
      },
    );
    if (_integer(json['schema_version'], 'paper.schema_version') != 1) {
      throw const FormatException('Unsupported paper schema version.');
    }
    final keywords = _list(json['keywords'], 'keywords')
        .map((value) => _boundedString(value, 'keyword', 1, 100))
        .toList(growable: false);
    final sections = _list(json['sections'], 'sections')
        .map((value) => PaperSectionPayload.fromJson(_map(value, 'section')))
        .toList(growable: false);
    final references = _list(json['references'], 'paper.references')
        .map((value) => ReferencePayload.fromJson(_map(value, 'paper reference')))
        .toList(growable: false);
    final warnings = _list(json['review_warnings'], 'paper.review_warnings')
        .map((value) => ReviewWarningPayload.fromJson(_map(value, 'paper warning')))
        .toList(growable: false);
    if (keywords.length > 10 || sections.isEmpty || sections.length > 15 ||
        sections.map((section) => section.id).toSet().length != sections.length ||
        references.length > 50 || warnings.length > 100) {
      throw const FormatException('The generated paper exceeds schema limits.');
    }
    final rawAuthors = json['authors'];
    final authors = rawAuthors != null
        ? _list(rawAuthors, 'paper.authors')
            .map((v) => AuthorMetadataPayload.fromJson(_map(v, 'author')))
            .toList(growable: false)
        : null;
    final rawAffiliations = json['affiliations'];
    final affiliations = rawAffiliations != null
        ? _list(rawAffiliations, 'paper.affiliations')
            .map((v) => AuthorAffiliationPayload.fromJson(_map(v, 'affiliation')))
            .toList(growable: false)
        : null;
    final rawFigures = json['figures'];
    final figures = rawFigures != null
        ? _list(rawFigures, 'paper.figures')
            .map((v) => StructuredFigurePayload.fromJson(_map(v, 'figure')))
            .toList(growable: false)
        : null;
    return PaperDraftPayload(
      schemaVersion: 1,
      title: _boundedString(json['title'], 'paper.title', 1, 300),
      abstractText: _boundedString(json['abstract'], 'paper.abstract', 0, 6000),
      keywords: keywords,
      sections: sections,
      references: references,
      reviewWarnings: warnings,
      pageLayout: json['page_layout'] != null
          ? _enumValue(json['page_layout'], 'paper.page_layout', const [
              'single_column',
              'two_column_academic',
            ])
          : 'single_column',
      authorInfo: _optionalBoundedString(json['author_info'], 'paper.author_info', 500),
      affiliation: _optionalBoundedString(json['affiliation'], 'paper.affiliation', 500),
      documentTemplate: json['document_template'] is String
          ? (json['document_template'] as String)
          : 'default',
      authors: authors,
      affiliations: affiliations,
      figures: figures,
      includeReviewNotesAppendix: json['include_review_notes_appendix'] == true,
      includeIndexTerms: json['include_index_terms'] is bool
          ? (json['include_index_terms'] as bool)
          : null,
      preprintOverlay: json['preprint_overlay'] is Map
          ? PreprintOverlayPayload.fromJson(Map<String, Object?>.from(json['preprint_overlay'] as Map))
          : null,
      publicationStatements: json['publication_statements'] is Map
          ? PublicationStatementsPayload.fromJson(
              Map<String, Object?>.from(json['publication_statements'] as Map),
            )
          : null,
    );
  }

  Map<String, Object?> toJson() => {
    'schema_version': schemaVersion,
    'title': title,
    'abstract': abstractText,
    'keywords': keywords,
    'sections': sections.map((section) => section.toJson()).toList(),
    'references': references.map((reference) => reference.toJson()).toList(),
    'review_warnings': reviewWarnings.map((warning) => warning.toJson()).toList(),
    'page_layout': pageLayout,
    if (authorInfo != null) 'author_info': authorInfo,
    if (affiliation != null) 'affiliation': affiliation,
    'document_template': documentTemplate,
    if (authors != null) 'authors': authors!.map((a) => a.toJson()).toList(),
    if (affiliations != null) 'affiliations': affiliations!.map((a) => a.toJson()).toList(),
    if (figures != null) 'figures': figures!.map((f) => f.toJson()).toList(),
    if (includeReviewNotesAppendix) 'include_review_notes_appendix': true,
    if (includeIndexTerms != null) 'include_index_terms': includeIndexTerms,
    if (preprintOverlay != null) 'preprint_overlay': preprintOverlay!.toJson(),
    if (publicationStatements != null) 'publication_statements': publicationStatements!.toJson(),
  };

  PaperDraftPayload copyWith({
    int? schemaVersion,
    String? title,
    String? abstractText,
    List<String>? keywords,
    List<PaperSectionPayload>? sections,
    List<ReferencePayload>? references,
    List<ReviewWarningPayload>? reviewWarnings,
    String? pageLayout,
    String? authorInfo,
    String? affiliation,
    String? documentTemplate,
    List<AuthorMetadataPayload>? authors,
    List<AuthorAffiliationPayload>? affiliations,
    List<StructuredFigurePayload>? figures,
    bool? includeReviewNotesAppendix,
    bool? includeIndexTerms,
    PreprintOverlayPayload? preprintOverlay,
    PublicationStatementsPayload? publicationStatements,
  }) => PaperDraftPayload(
    schemaVersion: schemaVersion ?? this.schemaVersion,
    title: title ?? this.title,
    abstractText: abstractText ?? this.abstractText,
    keywords: keywords ?? this.keywords,
    sections: sections ?? this.sections,
    references: references ?? this.references,
    reviewWarnings: reviewWarnings ?? this.reviewWarnings,
    pageLayout: pageLayout ?? this.pageLayout,
    authorInfo: authorInfo ?? this.authorInfo,
    affiliation: affiliation ?? this.affiliation,
    documentTemplate: documentTemplate ?? this.documentTemplate,
    authors: authors ?? this.authors,
    affiliations: affiliations ?? this.affiliations,
    figures: figures ?? this.figures,
    includeReviewNotesAppendix: includeReviewNotesAppendix ?? this.includeReviewNotesAppendix,
    includeIndexTerms: includeIndexTerms ?? this.includeIndexTerms,
    preprintOverlay: preprintOverlay ?? this.preprintOverlay,
    publicationStatements: publicationStatements ?? this.publicationStatements,
  );
}

class PaperSectionPayload {
  const PaperSectionPayload({
    required this.id,
    required this.heading,
    required this.content,
    required this.state,
  });

  final String id;
  final String heading;
  final String content;
  final String state;

  factory PaperSectionPayload.fromJson(Map<String, Object?> json) {
    _requireKeys(json, const {'id', 'heading', 'content', 'state'}, 'section');
    final id = _boundedString(json['id'], 'section.id', 2, 40);
    if (!_sectionIdPattern.hasMatch(id)) throw const FormatException('Invalid section ID.');
    return PaperSectionPayload(
      id: id,
      heading: _boundedString(json['heading'], 'section.heading', 1, 150),
      content: _boundedString(json['content'], 'section.content', 0, 25000000),
      state: _enumValue(json['state'], 'section.state', const [
        'draft', 'needs_input', 'not_applicable',
      ]),
    );
  }

  Map<String, Object?> toJson() => {
    'id': id, 'heading': heading, 'content': content, 'state': state,
  };

  PaperSectionPayload copyWith({
    String? id,
    String? heading,
    String? content,
    String? state,
  }) => PaperSectionPayload(
    id: id ?? this.id,
    heading: heading ?? this.heading,
    content: content ?? this.content,
    state: state ?? this.state,
  );
}

class ReviewWarningPayload {
  const ReviewWarningPayload({
    required this.code,
    required this.severity,
    required this.message,
    required this.sectionId,
  });

  final String code;
  final String severity;
  final String message;
  final String? sectionId;

  factory ReviewWarningPayload.fromJson(Map<String, Object?> json) {
    _requireKeys(
      json,
      const {'code', 'severity', 'message'},
      'warning',
      optional: const {'section_id'},
    );
    final sectionId = json['section_id'] == null
        ? null
        : _boundedString(json['section_id'], 'warning.section_id', 2, 40);
    if (sectionId != null && !_sectionIdPattern.hasMatch(sectionId)) {
      throw const FormatException('Invalid warning section ID.');
    }
    return ReviewWarningPayload(
      code: _enumValue(json['code'], 'warning.code', const [
        'MISSING_METHOD', 'MISSING_DATASET_DETAILS', 'MISSING_RESULTS',
        'MISSING_LIMITATIONS', 'CITATION_NEEDED', 'REFERENCE_INCOMPLETE',
        'CLAIM_NEEDS_REVIEW', 'INPUT_CONFLICT', 'SECTION_NOT_APPLICABLE',
        'GENERAL_REVIEW',
      ]),
      severity: _enumValue(json['severity'], 'warning.severity', const [
        'info', 'warning', 'critical',
      ]),
      message: _boundedString(json['message'], 'warning.message', 1, 1000),
      sectionId: sectionId,
    );
  }

  Map<String, Object?> toJson() => {
    'code': code,
    'severity': severity,
    'message': message,
    'section_id': sectionId,
  };

  String signature() => jsonEncode(toJson());
}

class GenerationMetaPayload {
  const GenerationMetaPayload({
    required this.providerName,
    required this.modelName,
    required this.durationMs,
    required this.inputTokens,
    required this.outputTokens,
    this.requestedWords,
    this.generatedWords,
    this.wordsPerSection,
    this.completionStatus,
    this.missingSections,
    this.evidenceRestrictions,
  });

  final String providerName;
  final String modelName;
  final int durationMs;
  final int? inputTokens;
  final int? outputTokens;
  final int? requestedWords;
  final int? generatedWords;
  final Map<String, int>? wordsPerSection;
  final String? completionStatus;
  final List<String>? missingSections;
  final List<String>? evidenceRestrictions;

  factory GenerationMetaPayload.fromJson(Map<String, Object?> json) {
    _requireKeys(json, const {
      'provider_name', 'model_name', 'duration_ms',
    }, 'meta', optional: const {
      'input_tokens', 'output_tokens',
      'requested_words', 'generated_words', 'words_per_section',
      'completion_status', 'missing_sections', 'evidence_restrictions',
    });
    final duration = _integer(json['duration_ms'], 'meta.duration_ms');
    final inputTokens = json['input_tokens'] == null
        ? null
        : _integer(json['input_tokens'], 'meta.input_tokens');
    final outputTokens = json['output_tokens'] == null
        ? null
        : _integer(json['output_tokens'], 'meta.output_tokens');
    if (duration < 0 || (inputTokens != null && inputTokens < 0) ||
        (outputTokens != null && outputTokens < 0)) {
      throw const FormatException('Generation metadata counts cannot be negative.');
    }

    final reqWords = json['requested_words'] == null
        ? null
        : _integer(json['requested_words'], 'meta.requested_words');
    final genWords = json['generated_words'] == null
        ? null
        : _integer(json['generated_words'], 'meta.generated_words');

    Map<String, int>? wordsPerSec;
    if (json['words_per_section'] is Map) {
      wordsPerSec = {};
      final map = json['words_per_section'] as Map;
      for (final entry in map.entries) {
        if (entry.value is int) {
          wordsPerSec[entry.key.toString()] = entry.value as int;
        }
      }
    }

    final compStatus = json['completion_status'] as String?;
    final missSec = json['missing_sections'] is List
        ? (json['missing_sections'] as List).map((e) => e.toString()).toList()
        : null;
    final evidRest = json['evidence_restrictions'] is List
        ? (json['evidence_restrictions'] as List).map((e) => e.toString()).toList()
        : null;

    return GenerationMetaPayload(
      providerName: _boundedString(json['provider_name'], 'meta.provider_name', 0, 100),
      modelName: _boundedString(json['model_name'], 'meta.model_name', 0, 100),
      durationMs: duration,
      inputTokens: inputTokens,
      outputTokens: outputTokens,
      requestedWords: reqWords,
      generatedWords: genWords,
      wordsPerSection: wordsPerSec,
      completionStatus: compStatus,
      missingSections: missSec,
      evidenceRestrictions: evidRest,
    );
  }

  Map<String, Object?> toJson() => {
    'provider_name': providerName,
    'model_name': modelName,
    'duration_ms': durationMs,
    'input_tokens': inputTokens,
    'output_tokens': outputTokens,
    if (requestedWords != null) 'requested_words': requestedWords,
    if (generatedWords != null) 'generated_words': generatedWords,
    if (wordsPerSection != null) 'words_per_section': wordsPerSection,
    if (completionStatus != null) 'completion_status': completionStatus,
    if (missingSections != null) 'missing_sections': missingSections,
    if (evidenceRestrictions != null) 'evidence_restrictions': evidenceRestrictions,
  };
}

class SectionRegenerationRequest {
  const SectionRegenerationRequest({
    required this.generationRequest,
    required this.currentPaper,
    required this.sectionId,
    this.userInstruction = '',
  });

  final GenerationRequest generationRequest;
  final PaperDraftPayload currentPaper;
  final String sectionId;
  final String userInstruction;

  factory SectionRegenerationRequest.create({
    required GenerationRequest generationRequest,
    required PaperDraftPayload currentPaper,
    required String sectionId,
    String userInstruction = '',
  }) {
    if (!_sectionIdPattern.hasMatch(sectionId)) {
      throw const FormatException('Invalid section ID.');
    }
    final target = currentPaper.sections
        .where((section) => section.id == sectionId)
        .firstOrNull;
    if (target == null) {
      throw const FormatException('Target section does not exist in current paper.');
    }
    if (target.state == 'not_applicable') {
      throw const FormatException('Cannot regenerate a not_applicable section.');
    }
    if (userInstruction.length > 2000) {
      throw const FormatException('User instruction must not exceed 2,000 characters.');
    }
    return SectionRegenerationRequest(
      generationRequest: generationRequest,
      currentPaper: currentPaper,
      sectionId: sectionId,
      userInstruction: userInstruction,
    );
  }

  Map<String, Object?> toJson() => {
    'schema_version': 1,
    'generation_request': generationRequest.toJson(),
    'current_paper': currentPaper.toJson(),
    'section_id': sectionId,
    'user_instruction': userInstruction,
  };

  String encode() => jsonEncode(toJson());
}

class SectionRegenerationResponse {
  const SectionRegenerationResponse({
    required this.section,
    required this.reviewWarnings,
  });

  final PaperSectionPayload section;
  final List<ReviewWarningPayload> reviewWarnings;

  factory SectionRegenerationResponse.fromJson(Map<String, Object?> json) {
    _requireKeys(json, const {
      'schema_version', 'section', 'review_warnings',
    }, 'section regeneration response');
    if (_integer(json['schema_version'], 'schema_version') != 1) {
      throw const FormatException('Unsupported section regeneration schema version.');
    }
    final section = PaperSectionPayload.fromJson(_map(json['section'], 'section'));
    if (section.content.trim().isEmpty) {
      throw const FormatException('Replacement section content must not be empty.');
    }
    if (section.state == 'not_applicable') {
      throw const FormatException('Replacement section cannot be not_applicable.');
    }
    final warnings = _list(json['review_warnings'], 'review_warnings')
        .map((value) => ReviewWarningPayload.fromJson(_map(value, 'review warning')))
        .toList(growable: false);
    if (warnings.length > 100) {
      throw const FormatException('Review warnings exceed schema limits.');
    }
    return SectionRegenerationResponse(
      section: section,
      reviewWarnings: warnings,
    );
  }

  Map<String, Object?> toJson() => {
    'schema_version': 1,
    'section': section.toJson(),
    'review_warnings': reviewWarnings.map((warning) => warning.toJson()).toList(),
  };
}

bool _sameWarnings(List<ReviewWarningPayload> first, List<ReviewWarningPayload> second) =>
    first.length == second.length &&
    List.generate(first.length, (index) => first[index].signature() == second[index].signature())
        .every((matches) => matches);

Map<String, Object?> _map(Object? value, String label) {
  if (value is! Map) throw FormatException('$label must be an object.');
  return Map<String, Object?>.from(value);
}

List<Object?> _list(Object? value, String label) {
  if (value is! List) throw FormatException('$label must be an array.');
  return List<Object?>.from(value);
}

void _requireKeys(
  Map<String, Object?> value,
  Set<String> required,
  String label, {
  Set<String> optional = const {},
}) {
  final missing = required.difference(value.keys.toSet());
  if (missing.isNotEmpty) {
    throw FormatException('$label is missing required fields: ${missing.join(", ")}.');
  }
  final allowed = {...required, ...optional};
  final unsupported = value.keys.toSet().difference(allowed);
  if (unsupported.isNotEmpty) {
    throw FormatException('$label contains unsupported fields: ${unsupported.join(", ")}.');
  }
}

String _string(Object? value, String label) {
  if (value is! String) throw FormatException('$label must be a string.');
  return value;
}

int _integer(Object? value, String label) {
  if (value is! int) throw FormatException('$label must be an integer.');
  return value;
}

String _boundedString(Object? value, String label, int minimum, int maximum) {
  final string = _string(value, label);
  if (string.length < minimum || string.length > maximum) {
    throw FormatException('$label has an invalid length.');
  }
  return string;
}

String? _optionalBoundedString(Object? value, String label, int maximum) =>
    value == null ? null : _boundedString(value, label, 0, maximum);

String _enumValue(Object? value, String label, List<String> choices) {
  final string = _string(value, label);
  if (!choices.contains(string)) throw FormatException('$label has an unsupported value.');
  return string;
}

class ClarificationQuestionPayload {
  const ClarificationQuestionPayload({
    required this.id,
    required this.question,
    required this.whyNeeded,
    this.isEssential = true,
    this.fieldKey,
    this.defaultValue,
  });

  final String id;
  final String question;
  final String whyNeeded;
  final bool isEssential;
  final String? fieldKey;
  final String? defaultValue;

  factory ClarificationQuestionPayload.fromJson(Map<String, Object?> json) =>
      ClarificationQuestionPayload(
        id: json['id'] as String,
        question: json['question'] as String,
        whyNeeded: (json['why_needed'] ?? '') as String,
        isEssential: (json['is_essential'] as bool?) ?? true,
        fieldKey: json['field_key'] as String?,
        defaultValue: json['default_value'] as String?,
      );

  Map<String, Object?> toJson() => {
    'id': id,
    'question': question,
    'why_needed': whyNeeded,
    'is_essential': isEssential,
    'field_key': fieldKey,
    'default_value': defaultValue,
  };
}

class AnalysisWarningPayload {
  const AnalysisWarningPayload({
    required this.code,
    required this.severity,
    required this.message,
    required this.whyItMatters,
    required this.potentialImpact,
  });

  final String code;
  final String severity;
  final String message;
  final String whyItMatters;
  final String potentialImpact;

  factory AnalysisWarningPayload.fromJson(Map<String, Object?> json) =>
      AnalysisWarningPayload(
        code: json['code'] as String,
        severity: (json['severity'] as String?) ?? 'warning',
        message: (json['message'] as String?) ?? '',
        whyItMatters: (json['why_it_matters'] as String?) ?? '',
        potentialImpact: (json['potential_impact'] as String?) ?? '',
      );

  Map<String, Object?> toJson() => {
    'code': code,
    'severity': severity,
    'message': message,
    'why_it_matters': whyItMatters,
    'potential_impact': potentialImpact,
  };
}

class DynamicOutlineSectionPayload {
  const DynamicOutlineSectionPayload({
    required this.id,
    required this.heading,
    required this.rationale,
  });

  final String id;
  final String heading;
  final String rationale;

  factory DynamicOutlineSectionPayload.fromJson(Map<String, Object?> json) =>
      DynamicOutlineSectionPayload(
        id: json['id'] as String,
        heading: json['heading'] as String,
        rationale: (json['rationale'] ?? '') as String,
      );

  Map<String, Object?> toJson() => {
    'id': id,
    'heading': heading,
    'rationale': rationale,
  };
}

class ResearchAnalysisRequestPayload {
  const ResearchAnalysisRequestPayload({
    required this.sourceMaterial,
    this.fileNames = const [],
    this.titleHint,
    this.userGuidance,
    this.userClarifications = const {},
  });

  final String sourceMaterial;
  final List<String> fileNames;
  final String? titleHint;
  final String? userGuidance;
  final Map<String, String> userClarifications;

  Map<String, Object?> toJson() => {
    'source_material': sourceMaterial,
    'file_names': fileNames,
    if (titleHint != null) 'title_hint': titleHint,
    if (userGuidance != null) 'user_guidance': userGuidance,
    'user_clarifications': userClarifications,
  };
}

class ResearchAnalysisResponsePayload {
  const ResearchAnalysisResponsePayload({
    required this.inferredTitle,
    required this.inferredField,
    required this.inferredQuestion,
    required this.inferredObjectives,
    required this.suggestedOutline,
    required this.questions,
    required this.warnings,
    required this.canProceedDirectly,
    required this.requiresClarification,
    this.methodologySummary,
    this.datasetSummary,
    this.resultsSummary,
    this.limitationsSummary,
    this.extractedReferences = const [],
  });

  List<ClarificationQuestionPayload> get clarificationQuestions => questions;

  final String inferredTitle;
  final String inferredField;
  final String inferredQuestion;
  final List<String> inferredObjectives;
  final List<DynamicOutlineSectionPayload> suggestedOutline;
  final List<ClarificationQuestionPayload> questions;
  final List<AnalysisWarningPayload> warnings;
  final bool canProceedDirectly;
  final bool requiresClarification;
  final String? methodologySummary;
  final String? datasetSummary;
  final String? resultsSummary;
  final String? limitationsSummary;
  final List<ReferencePayload> extractedReferences;

  factory ResearchAnalysisResponsePayload.fromJson(Map<String, Object?> json) =>
      ResearchAnalysisResponsePayload(
        inferredTitle: (json['inferred_title'] ?? '') as String,
        inferredField: (json['inferred_field'] ?? '') as String,
        inferredQuestion: (json['inferred_question'] ?? '') as String,
        inferredObjectives: ((json['inferred_objectives'] as List?) ?? [])
            .map((e) => e.toString())
            .toList(),
        suggestedOutline: ((json['suggested_outline'] as List?) ?? [])
            .map((e) => DynamicOutlineSectionPayload.fromJson(Map<String, Object?>.from(e as Map)))
            .toList(),
        questions: ((json['questions'] as List?) ?? [])
            .map((e) => ClarificationQuestionPayload.fromJson(Map<String, Object?>.from(e as Map)))
            .toList(),
        warnings: ((json['warnings'] as List?) ?? [])
            .map((e) => AnalysisWarningPayload.fromJson(Map<String, Object?>.from(e as Map)))
            .toList(),
        canProceedDirectly: (json['can_proceed_directly'] as bool?) ?? false,
        requiresClarification: (json['requires_clarification'] as bool?) ?? false,
        methodologySummary: json['methodology_summary'] as String?,
        datasetSummary: json['dataset_summary'] as String?,
        resultsSummary: json['results_summary'] as String?,
        limitationsSummary: json['limitations_summary'] as String?,
        extractedReferences: ((json['extracted_references'] as List?) ?? [])
            .map((e) => ReferencePayload.fromJson(Map<String, Object?>.from(e as Map)))
            .toList(),
      );
}
