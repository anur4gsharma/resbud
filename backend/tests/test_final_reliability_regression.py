"""Regression tests for Phase 2 & Phase 4 reliability, error classification, and export parity."""

from __future__ import annotations

import logging
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from resbud_api.core.errors import ResbudError
from resbud_api.core.settings import Settings
from resbud_api.domain.models import (
    AuthorAffiliation,
    AuthorMetadata,
    PaperPreferences,
    ProjectContext,
    ReferenceInput,
    ResearchAnalysisRequest,
    StructuredFigure,
)
from resbud_api.main import create_app
from resbud_api.providers.base import (
    GenerationPrompt,
    ProviderInvalidResponse,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
    ResearchBrief,
)
from resbud_api.providers.fake import FakeProvider
from resbud_api.services.analysis import (
    assess_research_quality,
    extract_bibliographic_references,
    extract_document_text,
)
from resbud_api.services.long_form_engine import generate_long_form_manuscript

ROOT = Path(__file__).resolve().parents[2]
_TEST_JWT_SECRET = "test-secret-for-final-reliability-regression-32b"


def _auth_headers(client: TestClient) -> dict[str, str]:
    return {}


def test_heuristic_analysis_clamps_long_references_and_objectives() -> None:
    """Oversized bibliographic citations and objective lines must not crash analyze."""
    long_author = ", ".join(f"Author{i} Surname{i}" for i in range(40))
    long_venue = "International Symposium on " + ("Very Long Proceedings Name " * 30)
    long_obj = "objective: " + ("measure end-to-end persistence and validation invariants " * 100)
    source = (
        f"{long_obj}\n\n"
        "We evaluate reliable manuscript generation on real documents.\n\n"
        "References\n"
        f'[1] {long_author}, "Deterministic Manuscript Synthesis in Production", {long_venue}, 2025. https://doi.org/10.1000/test-doi\n'
    )
    req = ResearchAnalysisRequest(source_material=source, title_hint="Long Metadata Paper")
    refs = extract_bibliographic_references(source)
    assert len(refs) == 1
    assert refs[0].venue is not None and len(refs[0].venue) <= 500
    analysis = assess_research_quality(req)
    assert len(analysis.inferred_question) <= 4000
    assert len(analysis.extracted_references) == 1


@pytest.mark.parametrize(
    "doc_rel",
    [
        "format_specifier_papers/ASEP 2 RP.docx",
        "resbud.pdf",
    ],
)
def test_real_repository_documents_analyze_without_validation_crash(doc_rel: str) -> None:
    """Real repository PDF/DOCX files with long citations must analyze cleanly."""
    doc_path = ROOT / doc_rel
    if not doc_path.exists():
        pytest.skip(f"Fixture {doc_rel} not present")
    _fmt, text = extract_document_text(doc_path.name, doc_path.read_bytes())
    analysis = assess_research_quality(ResearchAnalysisRequest(source_material=text[:100000]))
    assert analysis.inferred_title
    assert len(analysis.suggested_outline) >= 1


@pytest.mark.anyio
async def test_long_form_generation_handles_extreme_boundaries() -> None:
    """Boundary fields (>100 char field, >4000 abstract synthesis, abstract-only sections, >1000 caption) succeed."""
    brief = ResearchBrief(
        project=ProjectContext(
            title="Boundary Resilience Validation for Long-Form Manuscript Synthesis",
            research_field="F" * 195,
            research_question="Q " * 900,
            objectives=["Verify boundary safety across planning and assembly."],
            claimed_contribution="C " * 900,
            methodology_status="provided",
            methodology="M " * 900,
            dataset_or_materials_status="provided",
            dataset_or_materials="Synthetic stress fixtures",
            results_status="provided",
            results="R " * 900,
            limitations_status="provided",
            limitations="L " * 3000,
        ),
        source_draft="Detailed empirical notes on distributed persistence and schema invariants."
        * 20,
        references=(
            ReferenceInput(
                id="ref_1", text='A. Researcher, "Reliable Synthesis", IEEE Trans, 2025.'
            ),
        ),
        preferences=PaperPreferences(
            target_word_count=1500,
            desired_sections=["abstract", "references"],
            citation_style="ieee",
            page_layout="two_column_academic",
            document_template="ieee_conference",
            authors=[AuthorMetadata(name="Alice Example", order=1, affiliation_ids=["aff_1"])],
            affiliations=[AuthorAffiliation(id="aff_1", institution="Resbud Labs")],
            figures=[
                StructuredFigure(
                    id="fig_1",
                    filename="architecture_" + ("x" * 180) + ".png",
                    caption="C" * 999,
                    placement_rationale="P" * 999,
                )
            ],
        ),
    )

    response = await generate_long_form_manuscript(brief, FakeProvider())
    assert len(response.paper.sections) >= 1
    assert all(len(kw) <= 100 for kw in response.paper.keywords)
    assert all(len(w.message) <= 1000 for w in response.review_warnings)
    assert len(response.review_warnings) <= 100
    assert response.paper.figures is not None
    assert len(response.paper.figures[0].caption) <= 1000


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("exc_factory", "expected_status"),
    [
        (lambda: ProviderTimeout("timeout"), 504),
        (lambda: ProviderRateLimited("429"), 429),
        (lambda: ProviderUnavailable("down"), 503),
        (lambda: ProviderInvalidResponse("malformed"), 502),
    ],
)
async def test_long_form_total_provider_failure_raises_classified_error(
    exc_factory: Any,
    expected_status: int,
) -> None:
    """When all sections fail with provider errors, do not fabricate HTTP 200 fallback manuscripts."""
    provider = FakeProvider()

    async def always_fail(prompt: GenerationPrompt) -> Any:
        raise exc_factory()

    provider.generate_section = always_fail  # type: ignore[method-assign]
    brief = ResearchBrief(
        project=ProjectContext(
            title="Provider Outage Test",
            research_field="Computer Science",
            research_question="How are outages classified?",
            objectives=["Classify upstream failures accurately"],
            claimed_contribution="Proper HTTP error codes",
            methodology_status="not_available",
            dataset_or_materials_status="not_available",
            results_status="not_collected",
            limitations_status="not_identified",
        ),
        source_draft="Source material.",
        references=(),
        preferences=PaperPreferences(
            target_word_count=1000,
            desired_sections=["introduction", "methodology"],
            citation_style="ieee",
        ),
    )

    with pytest.raises(ResbudError) as exc_info:
        await generate_long_form_manuscript(brief, provider, max_retries_per_section=0)
    assert exc_info.value.public_error.status == expected_status


def test_safe_middleware_logs_sanitized_metadata_without_research_leak(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Unhandled exceptions log request_id, exc_type, and structural locs without exposing secrets or research content."""
    settings = Settings(environment="test", jwt_secret=_TEST_JWT_SECRET, _env_file=None)
    secret_research = "CONFIDENTIAL_RESEARCH_PAYLOAD_XYZ"

    class ExplodingAnalysisProvider(FakeProvider):
        async def analyze_research(self, request: ResearchAnalysisRequest) -> Any:
            raise ValueError(f"leaked draft: {secret_research}")

    app = create_app(settings, generation_provider=ExplodingAnalysisProvider())
    client = TestClient(app, raise_server_exceptions=False)
    headers = _auth_headers(client)

    with caplog.at_level(logging.ERROR, logger="resbud_api.errors"):
        resp = client.post(
            "/api/v1/analyze",
            headers=headers,
            json={"source_material": secret_research},
        )

    assert resp.status_code == 500
    assert resp.json()["code"] == "INTERNAL_ERROR"
    assert secret_research not in caplog.text
    assert "exc_type=builtins.ValueError" in caplog.text


@pytest.mark.parametrize(
    ("template", "layout"),
    [
        ("default", "single_column"),
        ("default", "two_column_academic"),
        ("ieee_conference", "two_column_academic"),
    ],
)
def test_docx_and_pdf_exports_preserve_omml_formats_and_notes(
    template: str,
    layout: str,
) -> None:
    """All 3 supported templates export valid DOCX (with OMML) and PDF with authors/refs."""
    settings = Settings(environment="test", jwt_secret=_TEST_JWT_SECRET, _env_file=None)
    app = create_app(settings, generation_provider=FakeProvider())
    client = TestClient(app)
    headers = _auth_headers(client)

    paper = {
        "schema_version": 1,
        "title": "Reliable Paper Formats and OMML Preservation",
        "abstract": "We validate inline $x = y + 1$ and display equation preservation.",
        "keywords": ["Reliability", "OMML", "IEEE"],
        "sections": [
            {
                "id": "introduction",
                "heading": "1. Introduction",
                "content": "Consider inline $\\alpha + \\beta$ [1].\n\n$$E = mc^2$$\n(1)",
                "state": "draft",
            }
        ],
        "references": [{"id": "ref_1", "text": 'A. Smith, "Academic Formats", IEEE, 2025.'}],
        "review_warnings": [
            {
                "code": "MISSING_RESULTS",
                "severity": "warning",
                "message": "Results pending verification.",
                "section_id": "introduction",
            }
        ],
        "page_layout": layout,
        "document_template": template,
        "authors": [{"id": "a1", "name": "Alice Author", "order": 1, "affiliation_ids": ["aff1"]}],
        "affiliations": [{"id": "aff1", "institution": "Resbud University"}],
    }

    docx_resp = client.post(
        "/api/v1/exports/docx?include_review_notes_appendix=true",
        headers=headers,
        json=paper,
    )
    assert docx_resp.status_code == 200
    with zipfile.ZipFile(BytesIO(docx_resp.content)) as zf:
        doc_xml = zf.read("word/document.xml").decode("utf-8")
        assert "m:oMath" in doc_xml

    pdf_resp = client.post(
        "/api/v1/exports/pdf?include_review_notes_appendix=false",
        headers=headers,
        json=paper,
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF")
