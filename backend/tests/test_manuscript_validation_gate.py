"""End-to-end regression tests for the centralized manuscript validation gate.

The tests exercise the exact defects observed in the supplied defective manuscript fixture:
internal instruction notes, unresolved placeholders, orphaned citations, unsafe equation
handling, incomplete figure registries, and undisclosed synthetic results.
"""

from __future__ import annotations

import asyncio
import json
from io import BytesIO
from pathlib import Path
from typing import Any

import pypdf
import pytest
from docx import Document

from resbud_api.domain.models import (
    AuthorMetadata,
    GenerationRequest,
    PaperDraft,
    PaperPreferences,
    PaperSection,
    ProjectContext,
    ReferenceInput,
    StructuredFigure,
)
from resbud_api.providers.base import ProviderResult, ResearchBrief
from resbud_api.providers.fake import FakeProvider
from resbud_api.services.docx_export import export_paper_docx
from resbud_api.services.figure_distributor import distribute_and_reindex_figures
from resbud_api.services.generation import generate_paper
from resbud_api.services.manuscript_sanitizer import (
    sanitize_manuscript_text,
    scan_text_for_leakage,
)
from resbud_api.services.manuscript_validator import validate_manuscript
from resbud_api.services.pdf_export import export_paper_pdf
from resbud_api.services.provenance import (
    ensure_provenance_disclosures,
    provenance_disclosure_coverage,
)
from resbud_api.services.reference_engine import process_manuscript_citations_and_bibliography

ROOT = Path(__file__).resolve().parents[2]
DEFECTIVE_PDF = ROOT / "format_specifier_papers" / "resbud-sarkarsetu.pdf"
FIXTURES = Path(__file__).parent / "fixtures"
REQUEST = json.loads((FIXTURES / "generation-request.valid.json").read_text())


def _paper(
    *,
    abstract: str = (
        "This study evaluates a controlled retrieval pipeline. The analysis reports the supplied "
        "evidence and identifies the boundaries of the available measurements for the reader."
    ),
    sections: list[PaperSection] | None = None,
    references: list[ReferenceInput] | None = None,
    figures: list[StructuredFigure] | None = None,
    authors: list[AuthorMetadata] | None = None,
) -> PaperDraft:
    return PaperDraft(
        schema_version=1,
        title="Validation Gate Study",
        abstract=abstract,
        keywords=["validation", "manuscript", "quality"],
        sections=sections
        or [
            PaperSection(
                id="introduction",
                heading="Introduction",
                content=(
                    "Retrieval systems combine sparse and dense evidence to answer questions. "
                    "This section defines the research question and the scope of the evaluation."
                ),
                state="draft",
            ),
            PaperSection(
                id="methodology",
                heading="Methodology",
                content="The protocol uses a paired design over a fixed evaluation corpus.",
                state="draft",
            ),
            PaperSection(
                id="results",
                heading="Results",
                content="The measured outcomes are reported in Table 1 and discussed below.",
                state="draft",
            ),
            PaperSection(
                id="limitations",
                heading="Limitations",
                content="The evaluation is limited to a single corpus and a single model family.",
                state="draft",
            ),
        ],
        references=references or [],
        review_warnings=[],
        figures=figures,
        authors=authors,
    )


def _brief(
    *,
    results_status: str = "provided",
    results: str | None = "Accuracy reached 81.7% on the evaluation corpus.",
    dataset_status: str = "provided",
    dataset: str | None = "Synthetic policy corpus of 120 questions.",
    source: str = "Synthetic data was used for the controlled evaluation.",
) -> ResearchBrief:
    return ResearchBrief(
        project=ProjectContext(
            title="Validation Gate Study",
            research_field="Computer Science",
            research_question="Does the validation gate reject unsafe manuscripts?",
            objectives=["Reject internal instructions", "Disclose simulated evidence"],
            claimed_contribution="A deterministic publication gate.",
            methodology_status="provided",
            methodology="Paired evaluation over a fixed corpus.",
            dataset_or_materials_status=dataset_status,  # type: ignore[arg-type]
            dataset_or_materials=dataset,
            results_status=results_status,  # type: ignore[arg-type]
            results=results,
            limitations_status="provided",
            limitations="Single corpus and single model family.",
        ),
        source_draft=source,
        references=(),
        preferences=PaperPreferences(
            target_word_count=3000,
            desired_sections=["introduction", "methodology", "results", "limitations"],
            citation_style="ieee",
        ),
    )


def test_defective_pdf_fixture_leaks_are_removed_by_shared_sanitizer() -> None:
    """Use the supplied defective manuscript PDF, not a synthetic reproduction."""
    if not DEFECTIVE_PDF.exists():
        pytest.skip("Fixture format_specifier_papers/resbud-sarkarsetu.pdf not present")
    reader = pypdf.PdfReader(str(DEFECTIVE_PDF))
    extracted = "\n".join(page.extract_text() or "" for page in reader.pages)

    # Precondition: the artifact contains the exact defect the gate must eliminate.
    assert "[Note:" in extracted
    assert "insert your verified" in extracted.lower()

    cleaned, removed = sanitize_manuscript_text(extracted)

    assert removed
    assert "[Note:" not in cleaned
    assert "insert your verified" not in cleaned.lower()
    assert "regenerate section" not in cleaned.lower()
    assert scan_text_for_leakage(cleaned) == []


def test_validator_blocks_placeholders_and_generator_instructions() -> None:
    paper = _paper(
        sections=[
            PaperSection(
                id="results",
                heading="Results",
                content=(
                    "The evaluation produced the following measurements.\n\n"
                    "[Note: Specific experimental results were not provided. Insert your verified data here.]\n\n"
                    "We used the Regenerate Section tool to complete the analysis."
                ),
                state="draft",
            )
        ]
    )

    report = validate_manuscript(paper)

    assert report.blocking
    assert "INTERNAL_INSTRUCTION_LEAKAGE" in report.blocking_codes or (
        "UNRESOLVED_PLACEHOLDER" in report.blocking_codes
    )
    assert not report.is_publication_ready


def test_validator_blocks_unresolved_citations_but_preserves_math_intervals() -> None:
    paper = _paper(
        sections=[
            PaperSection(
                id="introduction",
                heading="Introduction",
                content=(
                    "Prior work supports the bounded interval [0, 1] and the display relation "
                    "[eq-1], while the cited result is reported in [1]."
                ),
                state="draft",
            )
        ],
        references=[ReferenceInput(id="ref_1", text="A. Author, Reliable Study, 2024.")],
    )

    processed, warnings = process_manuscript_citations_and_bibliography(paper, _brief())
    content = processed.sections[0].content

    assert "[0, 1]" in content
    assert "[eq-1]" in content
    assert "[1]" in content
    assert not any("cannot be resolved" in warning.message for warning in warnings)

    report = validate_manuscript(processed)
    assert "UNRESOLVED_CITATION" not in report.blocking_codes
    assert "CITATION_REGISTRY_OK" in [finding.code for finding in report.findings]


def test_validator_blocks_unresolved_citation_numbers() -> None:
    paper = _paper(
        sections=[
            PaperSection(
                id="introduction",
                heading="Introduction",
                content="An unsupported claim cites a missing source [7].",
                state="draft",
            )
        ],
        references=[ReferenceInput(id="ref_1", text="A. Author, Reliable Study, 2024.")],
    )

    report = validate_manuscript(paper)

    assert "UNRESOLVED_CITATION" in report.blocking_codes
    assert not report.is_publication_ready


def test_synthetic_provenance_is_disclosed_in_all_required_locations() -> None:
    brief = _brief()
    paper = _paper()

    disclosed, warnings = ensure_provenance_disclosures(paper, brief)
    coverage = provenance_disclosure_coverage(disclosed, brief)

    assert warnings
    assert coverage["required"] is True
    assert coverage["category"] == "simulated"
    assert coverage["abstract"] is True
    assert coverage["methodology"] is True
    assert coverage["results"] is True
    assert coverage["limitations"] is True

    report = validate_manuscript(disclosed, brief)
    assert "UNDISCLOSED_PROVENANCE" not in report.blocking_codes
    assert "PROVENANCE_DISCLOSED" in [finding.code for finding in report.findings]


def test_validator_blocks_undisclosed_synthetic_results() -> None:
    brief = _brief()
    paper = _paper()

    report = validate_manuscript(paper, brief)

    assert "UNDISCLOSED_PROVENANCE" in report.blocking_codes
    assert not report.is_publication_ready


def test_figure_registry_is_unique_sequential_and_metadata_driven() -> None:
    paper = _paper(
        sections=[
            PaperSection(
                id="methodology",
                heading="Methodology",
                content=(
                    "The data acquisition pipeline is described in the first paragraph.\n\n"
                    "The preprocessing stage normalizes every input before the model receives it.\n\n"
                    "The training stage uses the same deterministic split for every configuration."
                ),
                state="draft",
            ),
            PaperSection(
                id="results",
                heading="Results",
                content=(
                    "The measured outcomes are summarized below.\n\n"
                    "The comparison isolates the contribution of each component."
                ),
                state="draft",
            ),
        ],
        figures=[
            StructuredFigure(
                id="FIG-001",
                filename="pipeline.png",
                caption="Overview of the data acquisition pipeline.",
                category="flowchart",
                related_section="methodology",
            ),
            StructuredFigure(
                id="FIG-002",
                filename="comparison.png",
                caption="Comparison of measured outcomes.",
                category="graph",
                related_section="results",
            ),
        ],
    )

    distributed = distribute_and_reindex_figures(paper)

    assert [figure.figure_order for figure in distributed.figures or []] == [1, 2]
    assert all(
        figure.caption.startswith(f"Fig. {figure.figure_order}.")
        for figure in distributed.figures or []
    )
    assert all(figure.referenced_in_text for figure in distributed.figures or [])
    section_text = "\n\n".join(section.content for section in distributed.sections)
    assert "![Fig. 1. Overview of the data acquisition pipeline.](FIG-001)" in section_text
    assert "![Fig. 2. Comparison of measured outcomes.](FIG-002)" in section_text

    report = validate_manuscript(distributed)
    figure_codes = {
        finding.code for finding in report.findings if finding.code.startswith("FIGURE_")
    }
    assert not report.blocking, [finding.code for finding in report.blocking]
    assert "FIGURE_REGISTRY_OK" in figure_codes


def test_figure_distributor_removes_duplicate_placements_and_keeps_metadata_caption() -> None:
    paper = _paper(
        sections=[
            PaperSection(
                id="methodology",
                heading="Methodology",
                content=(
                    "The withdrawal is executed by the caller.\n\n"
                    "![Divergent caption](FIG-001)\n\n"
                    "The pipeline continues with validation.\n\n"
                    "![Divergent caption again](FIG-001)"
                ),
                state="draft",
            )
        ],
        figures=[
            StructuredFigure(
                id="FIG-001",
                filename="pipeline.png",
                caption="Authoritative metadata caption.",
                category="flowchart",
                related_section="methodology",
            )
        ],
    )

    distributed = distribute_and_reindex_figures(paper)
    content = distributed.sections[0].content

    assert content.count("](FIG-001)") == 1
    assert "![Fig. 1. Authoritative metadata caption.](FIG-001)" in content
    assert "Divergent caption" not in content
    assert any("Duplicate placement" in warning.message for warning in distributed.review_warnings)


def test_equation_references_and_math_intervals_validate_cleanly() -> None:
    paper = _paper(
        sections=[
            PaperSection(
                id="methodology",
                heading="Methodology",
                content=(
                    "The transformation is bounded on the interval [0, 1].\n\n"
                    "$$E = mc^2$$ (1)\n\n"
                    "Equation (1) defines the relationship used throughout the protocol."
                ),
                state="draft",
            )
        ]
    )

    report = validate_manuscript(paper)

    blocking_codes = set(report.blocking_codes)
    assert not any(code.startswith("EQUATION_") for code in blocking_codes)
    assert not any(code.startswith("CITATION_") for code in blocking_codes)
    assert "EQUATION_REGISTRY_OK" in [finding.code for finding in report.findings]


def test_author_placeholders_are_blocking() -> None:
    paper = _paper(
        authors=[AuthorMetadata(name="Author Name", order=1)],
    )

    report = validate_manuscript(paper)

    assert "AUTHOR_PLACEHOLDER" in report.blocking_codes


class _LeakyLegacyProvider(FakeProvider):
    """Fake legacy provider that injects the exact defects the gate must stop."""

    async def generate_paper(self, generation_input: Any) -> ProviderResult:
        result = await super().generate_paper(generation_input)
        payload = json.loads(result.structured_output)
        payload["sections"][0]["content"] = (
            "The introduction cites a missing source [9].\n\n"
            "[Note: Insert your verified empirical findings here.]\n\n"
            "Use the Regenerate Section tool to finish this draft."
        )
        return ProviderResult(
            structured_output=json.dumps(payload),
            provider_name=result.provider_name,
            model_name=result.model_name,
            duration_ms=result.duration_ms,
        )


def test_generation_gate_downgrades_completion_and_removes_leaks() -> None:
    request = GenerationRequest.model_validate(REQUEST)

    response = asyncio.run(generate_paper(request, _LeakyLegacyProvider()))

    rendered_text = json.dumps(response.paper.model_dump(mode="json"))
    assert "[Note:" not in rendered_text
    assert "Insert your verified" not in rendered_text
    assert "Regenerate Section" not in rendered_text

    assert response.meta.completion_status != "completed"
    assert response.meta.completion_status == "partially_complete"
    blocking_warnings = [
        warning
        for warning in response.review_warnings
        if warning.severity == "critical" and "UNRESOLVED_CITATION" in warning.message
    ]
    assert blocking_warnings


def test_export_removes_internal_instructions_from_every_rendered_field() -> None:
    paper = _paper(
        abstract=(
            "This abstract summarizes the study. [Note: Insert your verified abstract here.]"
        ),
        sections=[
            PaperSection(
                id="introduction",
                heading="Introduction",
                content=(
                    "The introduction states the research question. "
                    "[Note: Insert your verified introduction here.]\n\n"
                    "The remaining evidence is reported below."
                ),
                state="draft",
            )
        ],
        references=[
            ReferenceInput(
                id="ref_1",
                text="[Note: Insert your verified reference here.]",
            )
        ],
        figures=[
            StructuredFigure(
                id="FIG-001",
                filename="pipeline.png",
                caption="Pipeline overview. [Note: Insert your verified caption here.]",
                category="flowchart",
            )
        ],
    )

    docx_bytes = export_paper_docx(paper)
    docx_text = "\n".join(paragraph.text for paragraph in Document(BytesIO(docx_bytes)).paragraphs)
    assert "Insert your verified" not in docx_text
    assert "[Note:" not in docx_text
    assert "The introduction states the research question." in docx_text

    pdf_bytes = export_paper_pdf(paper)
    reader = pypdf.PdfReader(BytesIO(pdf_bytes))
    pdf_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "Insert your verified" not in pdf_text
    assert "[Note:" not in pdf_text
    assert "The introduction states the research question." in pdf_text


def test_sanitizer_handles_large_base64_figure_uri_in_linear_time() -> None:
    """Large base64 data URIs without sentence delimiters must not trigger regex backtracking."""
    import time

    large_markdown = (
        "![Architecture](data:image/png;base64,"
        + "A" * 100_000
        + ")\n\nProse before.\n\nTODO remove this."
    )
    t0 = time.monotonic()
    cleaned, removed = sanitize_manuscript_text(large_markdown)
    elapsed = time.monotonic() - t0
    assert elapsed < 1.0
    assert "data:image/png;base64," in cleaned
    assert "TODO" not in cleaned
    assert any("TODO" in item for item in removed)
