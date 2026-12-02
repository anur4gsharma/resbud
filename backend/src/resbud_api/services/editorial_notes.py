"""Academic manuscript editorial note stripping and optional author review notes appendix formatting."""

from __future__ import annotations

import re

from resbud_api.domain.models import PaperDraft, PaperSection, ReferenceInput
from resbud_api.services.manuscript_sanitizer import sanitize_manuscript_text
from resbud_api.services.math_omml import repair_latex_control_chars

# Pattern matching bracketed editorial disclaimers, system placeholders, and review notes
# while strictly preserving citations ([1], [1-3], [Smith et al., 2024]) and math intervals ([0, 1]).
EDITORIAL_NOTE_PATTERN = re.compile(
    r"\[\s*(?:(?:Author|Editorial|Review|Methodological(?:\s+Scope)?|Scope)?\s*Note|Warning|Placeholder|Notice|Editor\'?s?\s*Note|TODO|Unresolved)\s*:[^\]]+\]",
    re.IGNORECASE,
)


def clean_editorial_notes_from_text(text: str) -> tuple[str, list[str]]:
    """Strip bracketed editorial notes from prose and return the sanitized text and extracted notes."""
    extracted_notes: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        raw = match.group(0).strip("[] \t\r\n")
        extracted_notes.append(raw)
        return ""

    repaired = repair_latex_control_chars(text)
    _ = EDITORIAL_NOTE_PATTERN.sub(_replace, repaired)
    # The shared sanitizer removes the broader class of placeholders, prompt residue, and
    # generator instructions before a manuscript can be exported.
    cleaned, _ = sanitize_manuscript_text(repaired)
    # Clean up redundant spaces and whitespace preceding punctuation
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"[ \t]+([.,;:!?])", r"\1", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip(), extracted_notes


def _prepare_export_references(references: list[ReferenceInput]) -> list[ReferenceInput]:
    """Return only printable, non-placeholder references and make their numbers consecutive."""
    prepared: list[ReferenceInput] = []
    for reference in references:
        if reference.is_cited is False:
            continue
        cleaned_text, _ = sanitize_manuscript_text(reference.text)
        cleaned_text = cleaned_text.strip()
        if not cleaned_text:
            continue
        if re.search(
            r"\b(?:TODO|TBD|TBA|citation needed|placeholder citation)\b", cleaned_text, re.I
        ):
            continue
        prepared.append(reference.model_copy(update={"text": cleaned_text}))

    if prepared and all(reference.citation_number is not None for reference in prepared):
        prepared.sort(key=lambda reference: reference.citation_number or 0)
        prepared = [
            reference.model_copy(update={"citation_number": index})
            for index, reference in enumerate(prepared, start=1)
        ]
    return prepared


def prepare_paper_for_export(
    paper: PaperDraft,
    include_review_notes_appendix: bool = False,
) -> tuple[PaperDraft, list[dict[str, str]]]:
    """Sanitize the paper's narrative by stripping bracketed editorial placeholders.

    If include_review_notes_appendix is True, returns a consolidated list of unresolved
    notes (extracted notes + structured review warnings) for the 'Author Review Notes' appendix.
    If False, returns an empty list so no appendix is generated.
    """
    all_notes: list[dict[str, str]] = []

    # Map section IDs to human-readable titles
    section_title_map: dict[str, str] = {
        section.id: re.sub(r"^\d+(?:\.\d+)*\.?\s*", "", section.heading).strip()
        for section in paper.sections
    }

    # 1. Clean Abstract
    cleaned_abstract, abstract_notes = clean_editorial_notes_from_text(paper.abstract)
    if include_review_notes_appendix:
        for note in abstract_notes:
            all_notes.append({"section": "Abstract", "message": note})

    # 2. Clean Sections
    sanitized_sections: list[PaperSection] = []
    for section in paper.sections:
        cleaned_content, sec_notes = clean_editorial_notes_from_text(section.content)
        sec_title = section_title_map.get(section.id, section.heading)
        if include_review_notes_appendix:
            for note in sec_notes:
                all_notes.append({"section": sec_title, "message": note})

        sanitized_sections.append(section.model_copy(update={"content": cleaned_content}))

    # 3. Incorporate Structured Review Warnings if requested
    if include_review_notes_appendix and paper.review_warnings:
        for warning in paper.review_warnings:
            target_sec = "General Review"
            if warning.section_id and warning.section_id in section_title_map:
                target_sec = section_title_map[warning.section_id]
            severity_tag = warning.severity.capitalize()
            msg = f"{severity_tag}: {warning.message}"
            all_notes.append({"section": target_sec, "message": msg})

    # Deduplicate notes while preserving encounter order
    seen: set[str] = set()
    deduped_notes: list[dict[str, str]] = []
    for entry in all_notes:
        key = f"{entry['section']}::{entry['message']}".lower()
        if key not in seen:
            seen.add(key)
            deduped_notes.append(entry)

    cleaned_title, _ = sanitize_manuscript_text(paper.title)
    cleaned_keywords = [
        keyword
        for keyword in (sanitize_manuscript_text(keyword)[0].strip() for keyword in paper.keywords)
        if keyword
    ]
    cleaned_author_info = (
        sanitize_manuscript_text(paper.author_info)[0].strip() if paper.author_info else None
    )
    cleaned_affiliation = (
        sanitize_manuscript_text(paper.affiliation)[0].strip() if paper.affiliation else None
    )
    cleaned_figures = None
    if paper.figures:
        cleaned_figures = [
            figure.model_copy(
                update={
                    "caption": sanitize_manuscript_text(figure.caption)[0].strip()
                    or figure.caption,
                    "description": (
                        sanitize_manuscript_text(figure.description)[0].strip()
                        if figure.description
                        else None
                    ),
                }
            )
            for figure in paper.figures
        ]

    sanitized_paper = paper.model_copy(
        update={
            "title": cleaned_title or "Untitled Manuscript",
            "abstract": cleaned_abstract,
            "keywords": cleaned_keywords,
            "sections": sanitized_sections,
            "author_info": cleaned_author_info,
            "affiliation": cleaned_affiliation,
            "figures": cleaned_figures,
            "references": _prepare_export_references(paper.references),
        }
    )

    # Export defense in depth: validate the sanitized paper that will actually be rendered.
    from resbud_api.domain.models import ReviewWarning
    from resbud_api.services.manuscript_validator import validate_manuscript

    report = validate_manuscript(sanitized_paper, for_export=True)
    if report.blocking:
        codes = ", ".join(dict.fromkeys(report.blocking_codes))
        sanitized_paper = sanitized_paper.model_copy(
            update={
                "review_warnings": [
                    *sanitized_paper.review_warnings,
                    ReviewWarning(
                        code="GENERAL_REVIEW",
                        severity="critical",
                        message=(
                            f"Export validation found {report.blocking_count} blocking issue(s): "
                            f"{codes}. The rendered manuscript is not publication-ready."
                        )[:1000],
                        section_id=None,
                    ),
                ][:100]
            }
        )

    return sanitized_paper, deduped_notes if include_review_notes_appendix else []
