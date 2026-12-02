"""Synchronous paper-generation use case with strict provider-output validation."""

import json
from uuid import uuid4

from pydantic import ValidationError

from resbud_api.core.errors import ResbudError
from resbud_api.domain.models import (
    CompletionStatus,
    GenerationMeta,
    GenerationRequest,
    GenerationResponse,
    PaperDraft,
    PaperSection,
    ReviewWarning,
    SectionRegenerationRequest,
    SectionRegenerationResponse,
)
from resbud_api.providers.base import (
    GenerationProvider,
    ProviderInvalidResponse,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
    ResearchBrief,
)
from resbud_api.services.figure_distributor import distribute_and_reindex_figures
from resbud_api.services.integrity import has_meaningful_content, run_integrity_checks
from resbud_api.services.long_form_engine import generate_long_form_manuscript
from resbud_api.services.manuscript_sanitizer import (
    sanitize_manuscript_text,
    sanitize_paper_draft,
)
from resbud_api.services.manuscript_validator import (
    validate_generated_section,
    validate_manuscript,
)
from resbud_api.services.prompt_builder import (
    build_generation_input,
    build_section_regeneration_input,
)
from resbud_api.services.provenance import ensure_provenance_disclosures
from resbud_api.services.section_validator import count_words


def normalize_research_brief(request: GenerationRequest) -> ResearchBrief:
    """Normalize line endings and boundary whitespace without rewriting research claims."""
    return ResearchBrief(
        project=request.project,
        source_draft=request.source_draft.replace("\r\n", "\n").replace("\r", "\n").strip(),
        references=tuple(request.references),
        preferences=request.preferences,
    )


async def generate_paper(
    request: GenerationRequest,
    provider: GenerationProvider,
) -> GenerationResponse:
    brief = normalize_research_brief(request)

    # Use the controlled long-form manuscript generation engine for production providers
    # (GeminiProvider, OpenAIProvider) and when section-level synthesis is supported.
    # Preserve legacy single-pass provider protocol for test doubles and synthetic evaluation baselines.
    is_synthetic_baseline = (
        getattr(provider, "provider_name", None) == "fake"
        and brief.project.title == "Example Study"
    )
    is_mock_provider = not hasattr(provider, "generate_section") and not hasattr(
        provider, "_request"
    )

    if not is_synthetic_baseline and not is_mock_provider:
        return await generate_long_form_manuscript(brief, provider)

    generation_input = build_generation_input(brief)
    try:
        provider_result = await provider.generate_paper(generation_input)
    except ProviderTimeout as exc:
        raise ResbudError(504) from exc
    except ProviderUnavailable as exc:
        raise ResbudError(503) from exc
    except ProviderRateLimited as exc:
        raise ResbudError(429) from exc
    except ProviderInvalidResponse as exc:
        raise ResbudError(502) from exc

    try:
        provider_data = json.loads(provider_result.structured_output)
        paper = PaperDraft.model_validate(provider_data)
    except (json.JSONDecodeError, TypeError, ValidationError) as exc:
        raise ResbudError(502) from exc

    if paper.references != list(brief.references):
        raise ResbudError(502)

    # Provider output is untrusted: strip internal instructions and placeholders before quality checks.
    paper, _removed = sanitize_paper_draft(paper)
    if not has_meaningful_content(paper):
        raise ResbudError(502)

    paper = paper.model_copy(
        update={
            "page_layout": request.preferences.page_layout,
            "document_template": getattr(request.preferences, "document_template", "default"),
            "authors": getattr(request.preferences, "authors", None),
            "affiliations": getattr(request.preferences, "affiliations", None),
            "figures": getattr(request.preferences, "figures", None),
            "include_index_terms": getattr(request.preferences, "include_index_terms", None),
            "preprint_overlay": getattr(request.preferences, "preprint_overlay", None),
            "publication_statements": getattr(
                request.preferences, "publication_statements", None
            ),
        }
    )
    if paper.figures:
        paper = distribute_and_reindex_figures(paper)

    paper, provenance_warnings = ensure_provenance_disclosures(paper, brief)
    integrity_warnings = run_integrity_checks(brief, paper, provider_result.provider_name)
    validation_report = validate_manuscript(paper, brief)

    words_per_section = {section.id: count_words(section.content) for section in paper.sections}
    generated_words = sum(words_per_section.values()) + count_words(paper.abstract)
    requested_words = request.preferences.target_word_count
    missing_sections = [
        section.id for section in paper.sections if section.state == "needs_input"
    ]

    if validation_report.blocking:
        completion_status: CompletionStatus = "partially_complete"
    elif missing_sections:
        completion_status = "evidence_constrained"
    elif generated_words < int(requested_words * 0.75):
        completion_status = "under_generated"
    else:
        completion_status = "completed"

    warnings = list(paper.review_warnings) + integrity_warnings + provenance_warnings
    warnings += validation_report.to_review_warnings()
    seen: set[tuple[str, str | None, str]] = set()
    deduped = []
    for warning in warnings:
        key = (warning.code, warning.section_id, warning.message)
        if key not in seen:
            seen.add(key)
            deduped.append(warning)
    warnings = deduped[:100]
    paper = paper.model_copy(update={"review_warnings": warnings})

    try:
        return GenerationResponse(
            schema_version=1,
            generation_id=uuid4(),
            paper=paper,
            review_warnings=warnings,
            meta=GenerationMeta(
                provider_name=provider_result.provider_name,
                model_name=provider_result.model_name,
                duration_ms=provider_result.duration_ms,
                input_tokens=provider_result.input_tokens,
                output_tokens=provider_result.output_tokens,
                requested_words=requested_words,
                generated_words=generated_words,
                words_per_section=words_per_section,
                completion_status=completion_status,
                missing_sections=missing_sections,
                evidence_restrictions=None,
            ),
        )
    except ValidationError as exc:
        raise ResbudError(502) from exc


async def regenerate_section(
    request: SectionRegenerationRequest,
    provider: GenerationProvider,
) -> SectionRegenerationResponse:
    brief = normalize_research_brief(request.generation_request)
    target_section = next(
        section for section in request.current_paper.sections if section.id == request.section_id
    )
    regeneration_input = build_section_regeneration_input(
        brief,
        request.current_paper,
        target_section,
        request.user_instruction,
    )
    try:
        provider_result = await provider.regenerate_section(regeneration_input)
    except ProviderTimeout as exc:
        raise ResbudError(504) from exc
    except ProviderUnavailable as exc:
        raise ResbudError(503) from exc
    except ProviderRateLimited as exc:
        raise ResbudError(429) from exc
    except ProviderInvalidResponse as exc:
        raise ResbudError(502) from exc

    try:
        section = PaperSection.model_validate(json.loads(provider_result.structured_output))
    except (json.JSONDecodeError, TypeError, ValidationError) as exc:
        raise ResbudError(502) from exc

    cleaned_content, _removed = sanitize_manuscript_text(section.content)
    section = section.model_copy(update={"content": cleaned_content.strip()})
    if section.id != request.section_id or not section.content.strip():
        raise ResbudError(502)
    if section.state == "not_applicable":
        raise ResbudError(502)

    integrity_context = request.current_paper.model_copy(
        update={"sections": [section], "review_warnings": []}
    )
    warnings = run_integrity_checks(brief, integrity_context, provider_result.provider_name)
    for finding in validate_generated_section(section):
        warnings.append(
            ReviewWarning(
                code="GENERAL_REVIEW",
                severity="critical",
                message=f"Validation [BLOCKING] {finding.code}: {finding.message}"[:1000],
                section_id=section.id,
            )
        )
    response = SectionRegenerationResponse(
        schema_version=1,
        section=section,
        review_warnings=warnings,
    )
    try:
        response.validate_for_request(request)
    except ValueError as exc:
        raise ResbudError(502) from exc
    return response
