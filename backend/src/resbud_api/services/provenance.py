"""Result provenance classification and mandatory synthetic-result disclosure.

The manuscript must never present simulated, illustrative, hypothetical, or unverified result
values as measured empirical findings. This module classifies the evidence supplied in the
research brief, produces a fixed disclosure sentence, and inserts that sentence into the
manuscript wherever the evidence status requires it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal, cast

from resbud_api.domain.models import PaperDraft, ReviewWarning
from resbud_api.providers.base import ResearchBrief

ProvenanceCategory = Literal[
    "measured",
    "user_supplied",
    "simulated",
    "illustrative",
    "hypothesis",
    "unverified",
]

_DISCLOSURE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "measured": (),
    "user_supplied": (),
    "simulated": ("simulat", "synthetic"),
    "illustrative": ("illustrative", "illustration"),
    "hypothesis": (
        "hypothes",
        "no empirical",
        "not conducted",
        "not collected",
        "proposed evaluation",
        "future evaluation",
    ),
    "unverified": ("unverified", "not independently verified", "provisional"),
}

_DISCLOSURE_SENTENCES: dict[str, str] = {
    "simulated": (
        "The quantitative results in this manuscript are derived from a simulated evaluation "
        "environment; they characterize model behavior under controlled synthetic conditions and "
        "are not measurements from a production deployment."
    ),
    "illustrative": (
        "The reported scenarios are illustrative examples constructed to explain the proposed "
        "methodology; they do not constitute measured empirical evidence."
    ),
    "hypothesis": (
        "No empirical experiments were conducted for this study; the reported outcomes are "
        "analytical hypotheses and proposed evaluation expectations rather than measured findings."
    ),
    "unverified": (
        "The result values discussed in this manuscript are unverified and must be independently "
        "confirmed before they are treated as empirical findings."
    ),
}

_METHODOLOGY_SENTENCES: dict[str, str] = {
    "simulated": (
        "The evaluation is conducted in a simulated environment using synthetic scenarios rather "
        "than a live operational deployment."
    ),
    "illustrative": (
        "The illustrative scenarios in this section are constructed examples, not measurements "
        "collected from a deployed system."
    ),
    "hypothesis": (
        "Because no empirical experiments were conducted, this section specifies the protocol that "
        "would be required to test the stated hypotheses."
    ),
    "unverified": (
        "The evidence base for this study remains provisional and has not been independently "
        "verified."
    ),
}

_LIMITATION_SENTENCES: dict[str, str] = {
    "simulated": (
        "A primary limitation of this study is that the reported quantitative behavior comes from "
        "simulation rather than independently measured production evidence."
    ),
    "illustrative": (
        "A primary limitation is that the reported scenarios are illustrative and have not been "
        "validated through empirical measurement."
    ),
    "hypothesis": (
        "A primary limitation is the absence of collected experimental evidence; the reported "
        "outcomes remain hypotheses to be tested."
    ),
    "unverified": (
        "A primary limitation is that the reported result values have not been independently "
        "verified."
    ),
}


@dataclass(frozen=True)
class ProvenanceAssessment:
    """Classified provenance for the supplied research evidence."""

    results: ProvenanceCategory
    methodology: ProvenanceCategory
    dataset: ProvenanceCategory
    rationale: str

    @property
    def categories(self) -> tuple[ProvenanceCategory, ...]:
        return (self.results, self.methodology, self.dataset)

    @property
    def requires_disclosure(self) -> bool:
        return any(category not in ("measured", "user_supplied") for category in self.categories)

    @property
    def disclosure_category(self) -> ProvenanceCategory:
        for category in ("simulated", "illustrative", "hypothesis", "unverified"):
            if category in self.categories:
                return cast(ProvenanceCategory, category)
        return "measured"

    @property
    def disclosure_sentence(self) -> str:
        return _DISCLOSURE_SENTENCES.get(self.disclosure_category, "")

    @property
    def methodology_sentence(self) -> str:
        return _METHODOLOGY_SENTENCES.get(self.disclosure_category, "")

    @property
    def limitation_sentence(self) -> str:
        return _LIMITATION_SENTENCES.get(self.disclosure_category, "")

    def summary(self) -> str:
        categories = ", ".join(dict.fromkeys(self.categories))
        return f"Result provenance classified as {categories}: {self.rationale}"


def _classify_text(
    status: str | None,
    text: str | None,
    *,
    provided_statuses: frozenset[str] = frozenset({"provided"}),
    unavailable_statuses: frozenset[str] = frozenset({"not_available", "unknown", "not_collected"}),
) -> tuple[ProvenanceCategory, str]:
    lowered = (text or "").lower()

    if any(marker in lowered for marker in ("illustrative", "illustration only")):
        return "illustrative", "the supplied material describes illustrative scenarios"
    if any(
        marker in lowered
        for marker in ("simulat", "synthetic", "synthetic data", "toy dataset", "mock data")
    ):
        return "simulated", "the supplied material describes simulated or synthetic evidence"
    if any(
        marker in lowered
        for marker in ("hypothetical", "projected", "anticipated", "expected to achieve")
    ):
        return "hypothesis", "the supplied material describes projected or hypothetical outcomes"

    if status == "not_collected":
        return "hypothesis", "no experiments were collected"
    if status in unavailable_statuses:
        return "unverified", "the evidence status is unavailable or unknown"
    if status in provided_statuses:
        if text and text.strip():
            return (
                "measured",
                "the supplied material reports measured or directly supplied evidence",
            )
        return "unverified", "the evidence status is provided but the evidence text is empty"
    return "unverified", "the evidence status is not sufficient to establish measurement"


def assess_provenance(brief: ResearchBrief | None) -> ProvenanceAssessment:
    """Classify the supplied evidence without inferring facts that the user did not provide."""
    if brief is None:
        return ProvenanceAssessment(
            results="unverified",
            methodology="unverified",
            dataset="unverified",
            rationale="no research brief was supplied",
        )

    project = brief.project
    results, results_reason = _classify_text(
        project.results_status,
        project.results,
    )
    methodology, methodology_reason = _classify_text(
        project.methodology_status,
        project.methodology,
    )
    dataset, dataset_reason = _classify_text(
        project.dataset_or_materials_status,
        project.dataset_or_materials,
    )

    # Source notes can be the only place where a synthetic evaluation is disclosed.
    source = brief.source_draft.lower()
    if results == "measured" and any(
        marker in source
        for marker in (
            "synthetic data",
            "simulated data",
            "simulated evaluation",
            "synthetic corpus",
        )
    ):
        results = "simulated"
        results_reason = "the source notes disclose a synthetic or simulated evaluation corpus"
    if dataset == "measured" and any(
        marker in source
        for marker in ("synthetic dataset", "simulated dataset", "synthetic corpus")
    ):
        dataset = "simulated"
        dataset_reason = "the source notes disclose a synthetic dataset"

    rationale = "; ".join(
        dict.fromkeys(part for part in (results_reason, methodology_reason, dataset_reason) if part)
    )
    return ProvenanceAssessment(
        results=results,
        methodology=methodology,
        dataset=dataset,
        rationale=rationale,
    )


def _contains_disclosure(text: str, category: str) -> bool:
    lowered = text.lower()
    return any(keyword in lowered for keyword in _DISCLOSURE_KEYWORDS.get(category, ()))


def _append_sentence(text: str, sentence: str) -> str:
    if not sentence:
        return text
    stripped = text.rstrip()
    if not stripped:
        return sentence
    return f"{stripped} {sentence}"


def _prepend_paragraph(text: str, sentence: str) -> str:
    if not sentence:
        return text
    stripped = text.strip()
    if not stripped:
        return sentence
    return f"{sentence}\n\n{stripped}"


def _find_section(paper: PaperDraft, *needles: str) -> int | None:
    for index, section in enumerate(paper.sections):
        haystack = f"{section.id} {section.heading}".lower()
        if any(needle in haystack for needle in needles):
            return index
    return None


def _update_section(paper: PaperDraft, index: int, content: str) -> PaperDraft:
    sections = list(paper.sections)
    sections[index] = sections[index].model_copy(update={"content": content})
    return paper.model_copy(update={"sections": sections})


def ensure_provenance_disclosures(
    paper: PaperDraft, brief: ResearchBrief | None
) -> tuple[PaperDraft, list[ReviewWarning]]:
    """Insert mandatory provenance disclosure prose when results are not measured evidence.

    Returns the updated paper and review warnings describing the provenance classification.
    """
    assessment = assess_provenance(brief)
    if not assessment.requires_disclosure:
        return paper, []

    category = assessment.disclosure_category
    disclosure = assessment.disclosure_sentence
    warnings: list[ReviewWarning] = []

    updated = paper
    if disclosure and not _contains_disclosure(updated.abstract, category):
        updated = updated.model_copy(
            update={"abstract": _append_sentence(updated.abstract, disclosure)[:6000]}
        )

    results_index = _find_section(updated, "result", "finding", "evaluation")
    if results_index is not None and disclosure:
        section = updated.sections[results_index]
        if not _contains_disclosure(section.content, category):
            updated = _update_section(
                updated,
                results_index,
                _prepend_paragraph(section.content, disclosure),
            )

    methodology_index = _find_section(updated, "method", "approach", "architecture")
    methodology_sentence = assessment.methodology_sentence
    if methodology_index is not None and methodology_sentence:
        section = updated.sections[methodology_index]
        if not _contains_disclosure(section.content, category):
            updated = _update_section(
                updated,
                methodology_index,
                _append_sentence(section.content, methodology_sentence),
            )

    limitations_index = _find_section(updated, "limitation", "discussion", "threat")
    limitation_sentence = assessment.limitation_sentence
    if limitations_index is not None and limitation_sentence:
        section = updated.sections[limitations_index]
        if not _contains_disclosure(section.content, category):
            updated = _update_section(
                updated,
                limitations_index,
                _append_sentence(section.content, limitation_sentence),
            )
    elif limitation_sentence and not _contains_disclosure(updated.abstract, category):
        updated = updated.model_copy(
            update={"abstract": _append_sentence(updated.abstract, limitation_sentence)[:6000]}
        )

    warnings.append(
        ReviewWarning(
            code="CLAIM_NEEDS_REVIEW",
            severity="warning",
            message=(
                f"Provenance disclosure inserted: {assessment.summary()}. The abstract, "
                "methodology, results, and limitations identify the evidence status explicitly."
            ),
            section_id=updated.sections[results_index].id if results_index is not None else None,
        )
    )
    return updated, warnings


def provenance_disclosure_coverage(
    paper: PaperDraft, brief: ResearchBrief | None
) -> dict[str, bool]:
    """Return which manuscript locations disclose the assessed provenance category."""
    assessment = assess_provenance(brief)
    if not assessment.requires_disclosure:
        return {"required": False}

    category = assessment.disclosure_category
    results_index = _find_section(paper, "result", "finding", "evaluation")
    methodology_index = _find_section(paper, "method", "approach", "architecture")
    limitations_index = _find_section(paper, "limitation", "discussion", "threat")
    return {
        "required": True,
        "category": category,  # type: ignore[dict-item]
        "abstract": _contains_disclosure(paper.abstract, category),
        "methodology": (
            _contains_disclosure(paper.sections[methodology_index].content, category)
            if methodology_index is not None
            else True
        ),
        "results": (
            _contains_disclosure(paper.sections[results_index].content, category)
            if results_index is not None
            else True
        ),
        "limitations": (
            _contains_disclosure(paper.sections[limitations_index].content, category)
            if limitations_index is not None
            else True
        ),
    }


def has_synthetic_language(text: str) -> bool:
    """Return True when text explicitly describes simulated or synthetic evidence."""
    return bool(
        re.search(
            r"\b(?:simulat(?:ed|ion)|synthetic|illustrative|hypothetical|unverified)\b",
            text,
            re.IGNORECASE,
        )
    )
