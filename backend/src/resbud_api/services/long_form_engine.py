"""Long-Form Manuscript Generation Engine: Controlled planning, section synthesis, and resilient assembly."""

from __future__ import annotations

import asyncio
from time import perf_counter
from uuid import uuid4

from resbud_api.core.errors import ResbudError
from resbud_api.domain.manuscript_plan import ManuscriptPlan, PlannedSection
from resbud_api.domain.models import (
    CompletionStatus,
    GenerationMeta,
    GenerationResponse,
    PaperDraft,
    PaperSection,
    ReviewWarning,
    StructuredFigure,
)
from resbud_api.providers.base import (
    GenerationProvider,
    ProviderInvalidResponse,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
    ResearchBrief,
)
from resbud_api.services.equation_engine import process_manuscript_equations
from resbud_api.services.figure_analyzer import analyze_figures
from resbud_api.services.figure_distributor import distribute_and_reindex_figures
from resbud_api.services.figure_planner import plan_figure_placements
from resbud_api.services.integrity import has_meaningful_content, run_integrity_checks
from resbud_api.services.manuscript_planner import create_manuscript_plan
from resbud_api.services.manuscript_validator import validate_manuscript
from resbud_api.services.provenance import ensure_provenance_disclosures
from resbud_api.services.reference_engine import process_manuscript_citations_and_bibliography
from resbud_api.services.section_generator import (
    build_section_prompt,
    execute_section_generation,
)
from resbud_api.services.section_validator import (
    count_words,
    perform_bounded_expansion,
    validate_section_depth,
)


def _extract_section_summary(section: PaperSection) -> str:
    """Extract a concise 1-2 sentence takeaway of a completed section for continuity."""
    paragraphs = [
        p.strip() for p in section.content.split("\n\n") if p.strip() and not p.startswith("|")
    ]
    if not paragraphs:
        return f"Section '{section.heading}' established relevant domain parameters."
    last_paragraph = paragraphs[-1]
    sentences = [s.strip() for s in last_paragraph.split(". ") if s.strip()]
    if sentences:
        return f"Section '{section.heading}' concluded: {sentences[-1]}."
    return f"Section '{section.heading}' concluded its analysis."


def _map_provider_exception_status(exc: Exception) -> int:
    if isinstance(exc, (ProviderTimeout, TimeoutError)):
        return 504
    if isinstance(exc, ProviderRateLimited):
        return 429
    if isinstance(exc, ProviderUnavailable):
        return 503
    return 502


def _create_fallback_section(section_plan: PlannedSection, _error_message: str) -> PaperSection:
    """Construct a neutral, self-contained section when provider generation is interrupted.

    The fallback never exposes provider errors, editor instructions, or bracketed placeholders to the
    manuscript. It states only the scope that the section was planned to cover and marks the section
    state so the client can request regeneration.
    """
    subsection_scope = "; ".join(sub.title for sub in section_plan.subsections if sub.title)
    scope_sentence = (
        f" The analysis is organized around {subsection_scope}."
        if subsection_scope
        else ""
    )
    purpose = section_plan.purpose.strip().rstrip(".")
    if len(purpose) >= 2 and purpose[0].isupper() and purpose[1].islower():
        purpose = purpose[0].lower() + purpose[1:]
    fallback_content = (
        f"This section addresses {purpose}.{scope_sentence} "
        "The discussion is limited to the evidence available at the time of preparation, and no "
        "empirical values are asserted beyond that evidence."
    )
    return PaperSection(
        id=section_plan.id,
        heading=section_plan.heading[:150],
        content=fallback_content,
        state="needs_input",
    )


async def generate_long_form_manuscript(
    brief: ResearchBrief,
    provider: GenerationProvider,
    max_retries_per_section: int = 2,
) -> GenerationResponse:
    """Execute controlled long-form manuscript generation with planning, section expansion, and failure recovery."""
    started = perf_counter()
    provider_name = getattr(provider, "provider_name", "unknown")
    model_name = getattr(provider, "model_name", getattr(provider, "_model", "default"))

    # Stage 1: Manuscript Planning
    plan: ManuscriptPlan = create_manuscript_plan(brief, provider)

    # Figure Analysis & Placement Planning
    input_figures = getattr(brief.preferences, "figures", None) or []
    planned_figures: list[StructuredFigure] = []
    figures_by_section: dict[str, list[StructuredFigure]] = {}

    if input_figures:
        analyzed_figures = analyze_figures(
            figures=input_figures,
            brief=brief,
            available_sections=[s.id for s in plan.sections],
        )
        planned_figures = plan_figure_placements(
            figures=analyzed_figures,
            section_ids=[s.id for s in plan.sections],
            document_template=getattr(brief.preferences, "document_template", "default"),
        )
        for fig in planned_figures:
            if fig.related_section and fig.placement_status != "omitted":
                figures_by_section.setdefault(fig.related_section, []).append(fig)

    assembled_sections: list[PaperSection] = []
    failure_warnings: list[ReviewWarning] = []
    previous_summary: str | None = None
    succeeded_sections = 0
    last_provider_exc: Exception | None = None

    # Stage 2: Controlled Section-by-Section Expansion
    for section_plan in plan.sections:
        section_prompt = build_section_prompt(
            brief=brief,
            plan=plan,
            section=section_plan,
            previous_section_summary=previous_summary,
            planned_figures=figures_by_section.get(section_plan.id, []),
        )

        section: PaperSection | None = None
        last_error = ""

        # Retry loop per section with exponential backoff (Requirement 5)
        for attempt in range(1, max_retries_per_section + 2):
            try:
                section = await execute_section_generation(
                    prompt=section_prompt,
                    section=section_plan,
                    provider=provider,
                )
                break
            except (TimeoutError, ProviderRateLimited) as exc:
                last_provider_exc = exc
                last_error = type(exc).__name__
                if attempt <= max_retries_per_section:
                    await asyncio.sleep(1.5 * attempt)
                    continue
            except (
                ProviderTimeout,
                ProviderUnavailable,
                ProviderInvalidResponse,
                Exception,
            ) as exc:
                last_provider_exc = exc
                last_error = type(exc).__name__
                if attempt <= max_retries_per_section:
                    await asyncio.sleep(1.0 * attempt)
                    continue

        if section is not None:
            succeeded_sections += 1
            # Stage 2b: Actual Depth Validation and Bounded Continuation (Prompt 3)
            val_result = validate_section_depth(section, section_plan, brief)
            if val_result.is_under_generated:
                section, val_result = await perform_bounded_expansion(
                    section=section,
                    section_plan=section_plan,
                    brief=brief,
                    val_result=val_result,
                    provider=provider,
                )
            if len(section.heading) > 150:
                section = section.model_copy(update={"heading": section.heading[:150]})
            assembled_sections.append(section)
            previous_summary = _extract_section_summary(section)
        else:
            # Resilient partial recovery: never discard the rest of the manuscript
            fallback = _create_fallback_section(section_plan, last_error or "interrupted")
            assembled_sections.append(fallback)
            warn_msg = (
                f"Section '{section_plan.heading[:150]}' could not be completed during "
                "initial synthesis and requires regeneration."
            )
            failure_warnings.append(
                ReviewWarning(
                    code="GENERAL_REVIEW",
                    message=warn_msg[:1000],
                    severity="warning",
                    section_id=section_plan.id,
                )
            )

    if succeeded_sections == 0 and last_provider_exc is not None:
        raise ResbudError(_map_provider_exception_status(last_provider_exc)) from last_provider_exc

    # Stage 3: Manuscript Assembly & Completion Reporting (Requirement 4)
    words_per_section = {s.id: count_words(s.content) for s in assembled_sections}
    abstract_words = count_words(plan.abstract)
    generated_words = sum(words_per_section.values()) + abstract_words
    requested_words = brief.preferences.target_word_count
    approx_output_tokens = int(generated_words * 1.35)

    missing_sections = [s.id for s in assembled_sections if s.state == "needs_input"]
    evidence_restrictions = list(plan.identified_limitations)

    # Determine completion status based on acceptance tolerance and evidence constraints
    completion_status: CompletionStatus
    if failure_warnings:
        completion_status = "partially_complete"
    elif generated_words >= int(requested_words * 0.75):
        completion_status = "completed"
    elif any(s.state == "needs_input" for s in assembled_sections) or evidence_restrictions:
        completion_status = "evidence_constrained"
    else:
        completion_status = "under_generated"

    safe_keywords = [kw.strip()[:100] for kw in plan.keywords if kw and kw.strip()][:10]
    paper = PaperDraft(
        schema_version=1,
        title=plan.title.strip()[:300],
        abstract=plan.abstract.strip()[:6000],
        keywords=safe_keywords,
        sections=assembled_sections[:15],
        references=list(brief.references)[:50],
        review_warnings=[],
        page_layout=brief.preferences.page_layout,
        document_template=getattr(brief.preferences, "document_template", "default"),
        authors=getattr(brief.preferences, "authors", None),
        affiliations=getattr(brief.preferences, "affiliations", None),
        figures=planned_figures if planned_figures else None,
        include_index_terms=getattr(brief.preferences, "include_index_terms", None),
        preprint_overlay=getattr(brief.preferences, "preprint_overlay", None),
        publication_statements=getattr(brief.preferences, "publication_statements", None),
    )

    if planned_figures:
        paper = distribute_and_reindex_figures(paper)

    if paper.references:
        paper, ref_warnings = process_manuscript_citations_and_bibliography(paper, brief)
        failure_warnings.extend(ref_warnings)

    paper, eq_warnings = process_manuscript_equations(paper)
    failure_warnings.extend(eq_warnings)

    paper, provenance_warnings = ensure_provenance_disclosures(paper, brief)
    failure_warnings.extend(provenance_warnings)

    # Recompute final word counts after sanitization and provenance disclosure.
    words_per_section = {s.id: count_words(s.content) for s in paper.sections}
    generated_words = sum(words_per_section.values()) + count_words(paper.abstract)
    approx_output_tokens = int(generated_words * 1.35)

    if not has_meaningful_content(paper):
        raise ResbudError(502)

    # Stage 4: Research Integrity & Completion Review Warnings
    integrity_warnings = run_integrity_checks(brief, paper, provider_name)
    validation_report = validate_manuscript(paper, brief)
    if validation_report.blocking:
        # A manuscript with a blocking validation finding is never complete or publication-ready.
        completion_status = "partially_complete"
    completion_msg = (
        f"Manuscript Completion: [{completion_status.upper()}]. "
        f"Generated {generated_words} of {requested_words} requested words across {len(assembled_sections)} sections. "
        f"Validation: {validation_report.blocking_count} blocking, "
        f"{validation_report.warning_count} warning, {validation_report.info_count} informational finding(s)."
    )
    if evidence_restrictions:
        restriction_snippet = evidence_restrictions[0].strip()
        remaining = max(0, 1000 - len(completion_msg) - 16)
        if remaining >= 20 and restriction_snippet:
            if len(restriction_snippet) > remaining:
                restriction_snippet = restriction_snippet[: remaining - 3].rstrip() + "..."
            completion_msg += f" Limitations: {restriction_snippet}."
    if len(completion_msg) > 1000:
        completion_msg = completion_msg[:997].rstrip() + "..."
    completion_warning = ReviewWarning(
        code="GENERAL_REVIEW",
        message=completion_msg,
        severity="info"
        if completion_status in ("completed", "evidence_constrained")
        else "warning",
        section_id=None,
    )

    raw_warnings = (
        [completion_warning]
        + list(paper.review_warnings)
        + integrity_warnings
        + failure_warnings
        + validation_report.to_review_warnings()
    )
    seen_warn_keys: set[tuple[str, str | None, str]] = set()
    severity_rank = {"critical": 0, "warning": 1, "info": 2}
    deduped_warnings: list[ReviewWarning] = []
    for w in raw_warnings:
        msg = w.message.strip()[:1000] if len(w.message) > 1000 else w.message
        normalized = w if msg == w.message else w.model_copy(update={"message": msg})
        key = (normalized.code, normalized.section_id, normalized.message)
        if key not in seen_warn_keys:
            seen_warn_keys.add(key)
            deduped_warnings.append(normalized)
    deduped_warnings.sort(key=lambda w: severity_rank.get(w.severity, 3))
    all_warnings = deduped_warnings[:100]
    paper = paper.model_copy(update={"review_warnings": all_warnings})

    elapsed_ms = int((perf_counter() - started) * 1000)

    return GenerationResponse(
        schema_version=1,
        generation_id=uuid4(),
        paper=paper,
        review_warnings=all_warnings,
        meta=GenerationMeta(
            provider_name=provider_name,
            model_name=str(model_name),
            duration_ms=elapsed_ms,
            input_tokens=None,
            output_tokens=approx_output_tokens,
            requested_words=requested_words,
            generated_words=generated_words,
            words_per_section=words_per_section,
            completion_status=completion_status,
            missing_sections=missing_sections,
            evidence_restrictions=evidence_restrictions,
        ),
    )
