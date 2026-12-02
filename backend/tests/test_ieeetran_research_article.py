"""Comprehensive tests for the IEEEtran Two-Column Research Paper format (2607.01904v3.pdf reference)."""

from __future__ import annotations

import base64
import io
import zipfile
from xml.etree import ElementTree as ET

import httpx
import pytest
from fastapi import FastAPI
from PIL import Image
from pypdf import PdfReader

from resbud_api.core.settings import Settings
from resbud_api.domain.models import (
    AuthorAffiliation,
    AuthorMetadata,
    PaperDraft,
    PaperSection,
    PreprintOverlay,
    PublicationStatements,
    ReferenceInput,
    StructuredFigure,
)
from resbud_api.main import create_app
from resbud_api.services.docx_export import export_paper_docx
from resbud_api.services.pdf_export import export_paper_pdf
from resbud_api.templates.ieeetran_research_article import (
    IEEETRAN_TEMPLATE_ID,
    build_ieeetran_author_block,
    format_ieeetran_appendix_heading,
    format_ieeetran_figure_caption,
    format_ieeetran_heading_1,
    format_ieeetran_heading_2,
    format_ieeetran_heading_3,
    format_ieeetran_table_caption,
)
from resbud_api.templates.registry import get_template, list_templates

W_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
MATH_NS = {"m": "http://schemas.openxmlformats.org/officeDocument/2006/math"}


def _app() -> FastAPI:
    return create_app(Settings(environment="test", _env_file=None))


def _make_sample_png_data_uri(
    width: int = 420, height: int = 240, color: tuple[int, int, int] = (30, 80, 160)
) -> str:
    img = Image.new("RGB", (width, height), color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def build_ieeetran_regression_manuscript(*, enable_preprint: bool = False) -> PaperDraft:
    """Construct the Phase-16 6-author, 3-affiliation acceptance manuscript."""
    fig1_uri = _make_sample_png_data_uri(440, 220, (42, 92, 168))
    fig2_uri = _make_sample_png_data_uri(820, 260, (24, 128, 96))

    return PaperDraft(
        schema_version=1,
        title="AI Writes Faster Than Humans Can Review: A Longitudinal Study of an Enterprise Mandate",
        abstract=(
            "Enterprises increasingly mandate the use of AI coding tools and set ambitious "
            "productivity targets, yet there is little longitudinal evidence on whether such "
            "targets are reached, how, and at what cost. Using a panel of 802 developers and "
            "196,212 pull requests, we estimate within-developer adoption effects via staggered "
            "difference-in-differences and examine downstream code-review pressure."
        ),
        keywords=["AI coding tools", "productivity", "code review"],
        page_layout="two_column_academic",
        document_template=IEEETRAN_TEMPLATE_ID,
        authors=[
            AuthorMetadata(
                id="a1",
                name="Alice Chen",
                order=1,
                affiliation_ids=["aff1"],
                author_footnote="Alice Chen is now at Example Labs; work done while at University A.",
            ),
            AuthorMetadata(id="a2", name="Bob Patel", order=2, affiliation_ids=["aff1"]),
            AuthorMetadata(id="a3", name="Carol Diaz", order=3, affiliation_ids=["aff2"]),
            AuthorMetadata(id="a4", name="David Kim", order=4, affiliation_ids=["aff3"]),
            AuthorMetadata(id="a5", name="Elena Novak", order=5, affiliation_ids=["aff2"]),
            AuthorMetadata(id="a6", name="Frank Okafor", order=6, affiliation_ids=["aff1"]),
        ],
        affiliations=[
            AuthorAffiliation(id="aff1", institution="Carnegie Mellon University"),
            AuthorAffiliation(id="aff2", institution="Stanford University"),
            AuthorAffiliation(id="aff3", institution="Independent Researcher"),
        ],
        figures=[
            StructuredFigure(
                id="fig_1",
                filename="ai_users.png",
                caption="Monthly AI tool users across cohorts.",
                data_uri=fig1_uri,
                width=440,
                height=220,
                column_span="column_width",
                figure_order=1,
                referenced_in_text=True,
                placement_status="assigned",
            ),
            StructuredFigure(
                id="fig_2",
                filename="capability_events.png",
                caption="Accumulated use versus model-release event studies across adoption cohorts.",
                data_uri=fig2_uri,
                width=820,
                height=260,
                column_span="full_width",
                figure_order=2,
                referenced_in_text=True,
                placement_status="assigned",
            ),
        ],
        sections=[
            PaperSection(
                id="introduction",
                heading="Introduction",
                state="draft",
                content=(
                    "Enterprises are adopting AI coding tools across entire engineering organizations "
                    "[1]. Controlled experiments report speedups on isolated tasks [2], whereas "
                    "longitudinal organizational evidence remains scarce.\n\n"
                    "We study a documented enterprise mandate and measure monthly pull-request "
                    "throughput $y_{it}$ for developer $i$ in month $t$ using panel telemetry."
                ),
            ),
            PaperSection(
                id="methods",
                heading="Methods",
                state="draft",
                content=(
                    "## Empirical Design and Data Sources\n\n"
                    "We combine repository event logs with subscription telemetry to trace "
                    "adoption timing.[^1]\n\n"
                    "### Pull-request and review history\n\n"
                    "We extract each pull request's timestamps, review events, and merge outcomes.\n\n"
                    "### AI-tool usage logs\n\n"
                    "Subscription records capture monthly active users as shown in Fig. 1.\n\n"
                    "![Monthly AI tool users across cohorts.](fig_1)\n\n"
                    "## Statistical Model\n\n"
                    "Our baseline two-way fixed-effects specification models throughput $\\log(y_{it})$ as:\n\n"
                    "$$\\log(y_{it}) = \\alpha_i + \\beta_1 \\text{Adopted}_{it} + \\beta_2 \\text{Post}_t + \\varepsilon_{it}$$\n\n"
                    "To separate adoption jumps from accumulated use, we estimate:\n\n"
                    "$$\\begin{aligned}\n"
                    "\\log(y_{it}) &= \\alpha_i + \\beta_1 \\text{Adopted}_{it} \\\\\n"
                    "&\\quad + \\beta \\log(1 + \\text{CumAI}_{i,t-1}) + \\theta \\text{Post}_t + \\varepsilon_{it}\n"
                    "\\end{aligned}$$\n\n"
                    "[^1]: The partner organization limited its role to anonymized telemetry sharing."
                ),
            ),
            PaperSection(
                id="findings",
                heading="Findings",
                state="draft",
                content=(
                    "## Main Throughput Estimates\n\n"
                    "TABLE I: Developer-level difference-in-differences estimates.\n\n"
                    "| Outcome | AI Adopted | Post Mandate |\n"
                    "| --- | --- | --- |\n"
                    "| log(Monthly PRs) | +0.354*** | +0.093* |\n"
                    "| log(1+Avg PR Size) | +0.317*** | +0.286*** |\n"
                    "| Merge Rate | +0.006 | -0.013* |\n\n"
                    "Adoption increases monthly PR throughput substantially while shifting review "
                    "load toward automated bots. As illustrated in Fig. 2, accumulated usage explains "
                    "the sustained trajectory more consistently than discrete release dates.\n\n"
                    "![Accumulated use versus model-release event studies across adoption cohorts.](fig_2)"
                ),
            ),
            PaperSection(
                id="conclusion",
                heading="Conclusion",
                state="draft",
                content=(
                    "Organizational AI transformation unfolds through accumulated tool fluency and "
                    "shifts in review capacity rather than through a mandate deadline alone."
                ),
            ),
            PaperSection(
                id="appendix_a",
                heading="Appendix A: Dataset Summary",
                state="draft",
                content=(
                    "## Dataset Overview\n\n"
                    "TABLE II: Summary of longitudinal panel and repository datasets.\n\n"
                    "| Quantity | Value |\n"
                    "| --- | --- |\n"
                    "| Developers (panel) | 802 |\n"
                    "| Pull requests (non-bot) | 196,212 |\n"
                    "| Repositories (active) | 364 |"
                ),
            ),
            PaperSection(
                id="appendix_b",
                heading="Appendix B: Automated-Account Detection",
                state="draft",
                content=(
                    "We identify automated review accounts using lexical patterns and behavioral "
                    "event-diversity thresholds across all 364 repositories."
                ),
            ),
        ],
        references=[
            ReferenceInput(
                id="ref1",
                citation_number=1,
                publication_type="journal_article",
                authors=["Hao He", "Bogdan Vasilescu"],
                title="Longitudinal Effects of Enterprise AI Adoption",
                venue="IEEE Transactions on Software Engineering",
                volume="52",
                issue="7",
                pages="2173-2187",
                year=2026,
                text="H. He and B. Vasilescu, Longitudinal Effects of Enterprise AI Adoption, IEEE TSE, 2026.",
            ),
            ReferenceInput(
                id="ref2",
                citation_number=2,
                publication_type="conference_paper",
                authors=["Alberto Bacchelli", "Christian Bird"],
                title="Expectations, Outcomes, and Challenges of Modern Code Review",
                venue="International Conference on Software Engineering (ICSE)",
                pages="712-721",
                year=2013,
                text="A. Bacchelli and C. Bird, ICSE, 2013.",
            ),
        ],
        review_warnings=[],
        publication_statements=PublicationStatements(
            data_availability="The empirical dataset is proprietary; statistical analysis scripts are archived.",
            supplementary_material="Extended robustness checks appear in Appendices A and B.",
        ),
        preprint_overlay=PreprintOverlay(
            enabled=enable_preprint,
            arxiv_id="2607.01904",
            version="v3",
            subject_classification="cs.SE",
            submission_date="10 Nov 2026",
        )
        if enable_preprint
        else None,
    )


def test_ieeetran_template_registry_preserves_existing_presets() -> None:
    tpl = get_template(IEEETRAN_TEMPLATE_ID)
    assert tpl.template_id == "ieeetran_research_article"
    assert tpl.display_name == "IEEEtran Two-Column Research Paper"
    assert tpl.category == "Academic Research"
    assert tpl.default_page_layout == "two_column_academic"
    assert tpl.default_citation_format == "ieee"
    assert tpl.default_equation_format == "omml"
    assert tpl.column_count == 2
    assert tpl.column_spacing_twips == 240
    assert abs(tpl.margins.left - 0.68) < 1e-6
    assert abs(tpl.margins.right - 0.68) < 1e-6
    assert tpl.heading_styles.level_1_bold is False
    assert tpl.heading_styles.level_1_small_caps is True
    assert tpl.heading_styles.level_3_numbering == "lowercase_paren"

    # Existing presets remain untouched
    conf = get_template("ieee_conference")
    assert conf.template_id == "ieee_conference"
    assert conf.display_name == "IEEE Conference Paper"
    assert conf.heading_styles.level_1_bold is True

    ids = {t.template_id for t in list_templates()}
    assert {"default", "ieee_conference", "ieeetran_research_article"}.issubset(ids)


def test_ieeetran_formatting_helpers_and_author_grouping() -> None:
    assert format_ieeetran_heading_1(1, "Introduction") == "I. INTRODUCTION"
    assert format_ieeetran_heading_1(4, "References") == "REFERENCES"
    assert format_ieeetran_heading_2(1, "Empirical Design") == "A. Empirical Design"
    assert format_ieeetran_heading_3(1, "Pull-request history") == "a) Pull-request history:"
    assert format_ieeetran_appendix_heading(1, "Appendix A: Dataset Summary") == (
        "APPENDIX A",
        "DATASET SUMMARY",
    )
    assert format_ieeetran_table_caption(1, "TABLE I: Summary") == ("TABLE I:", "Summary")
    assert format_ieeetran_figure_caption(1, "Fig. 1. Users") == "Fig. 1: Users"

    paper = build_ieeetran_regression_manuscript()
    block = build_ieeetran_author_block(paper.authors, paper.affiliations)
    assert [a.name for a in block.authors] == [
        "Alice Chen",
        "Bob Patel",
        "Carol Diaz",
        "David Kim",
        "Elena Novak",
        "Frank Okafor",
    ]
    assert [a.markers for a in block.authors] == ["*", "*", "†", "‡", "†", "*"]
    assert [(af.marker, af.text) for af in block.affiliations] == [
        ("*", "Carnegie Mellon University"),
        ("†", "Stanford University"),
        ("‡", "Independent Researcher"),
    ]
    assert block.footnotes == [
        "Alice Chen is now at Example Labs; work done while at University A."
    ]


def test_ieeetran_docx_export_structure_geometry_omml_booktabs_footnotes() -> None:
    paper = build_ieeetran_regression_manuscript(enable_preprint=False)
    docx_bytes = export_paper_docx(paper)
    assert len(docx_bytes) > 5000

    with zipfile.ZipFile(io.BytesIO(docx_bytes)) as zf:
        names = set(zf.namelist())
        assert "word/document.xml" in names
        assert "word/footnotes.xml" in names
        doc_root = ET.fromstring(zf.read("word/document.xml"))
        fn_root = ET.fromstring(zf.read("word/footnotes.xml"))
        footer_texts = [
            "".join(t.text or "" for t in ET.fromstring(zf.read(n)).findall(".//w:t", W_NS))
            for n in names
            if n.startswith("word/footer") and n.endswith(".xml")
        ]

    # Verify US Letter page geometry and 2-column 240-twip gutter
    sect_prs = doc_root.findall(".//w:sectPr", W_NS)
    assert len(sect_prs) >= 2
    pg_sz = sect_prs[0].find("w:pgSz", W_NS)
    assert pg_sz is not None
    assert pg_sz.attrib[f"{{{W_NS['w']}}}w"] == "12240"  # 8.5 in
    assert pg_sz.attrib[f"{{{W_NS['w']}}}h"] == "15840"  # 11.0 in

    cols_elems = doc_root.findall(".//w:cols", W_NS)
    assert any(
        c.attrib.get(f"{{{W_NS['w']}}}num") == "2"
        and c.attrib.get(f"{{{W_NS['w']}}}space") == "240"
        for c in cols_elems
    )

    # Verify native OMML equations exist (both inline and display)
    omml_nodes = doc_root.findall(".//m:oMath", MATH_NS)
    assert len(omml_nodes) >= 4

    # Verify no Index Terms by default, and Appendix headings present
    all_text = "".join(t.text or "" for t in doc_root.findall(".//w:t", W_NS))
    assert "Index Terms" not in all_text
    assert "Abstract" in all_text
    assert "Data Availability." in all_text
    assert "Supplementary Material." in all_text
    assert "Appendix A" in all_text
    assert "Appendix B" in all_text
    assert "Fig. 1:" in all_text
    assert "TABLE I:" in all_text
    assert "arXiv:" not in all_text

    # Verify footnotes.xml contains body footnote and Page 1 footer contains author footnote
    fn_text = "".join(t.text or "" for t in fn_root.findall(".//w:t", W_NS))
    combined_notes_text = fn_text + " " + " ".join(footer_texts)
    assert "Alice Chen is now at Example Labs" in combined_notes_text
    assert "anonymized telemetry sharing" in fn_text
    # Verify IEEE citations [1], [2] were NOT altered to (1), (2)
    assert "[1]" in all_text
    assert "[2]" in all_text

    # Verify booktabs table has no insideV vertical borders
    tbl_borders = doc_root.findall(".//w:tblBorders", W_NS)
    assert any(
        b.find("w:insideV", W_NS) is not None
        and b.find("w:insideV", W_NS).attrib.get(f"{{{W_NS['w']}}}val") == "none"
        and b.find("w:top", W_NS) is not None
        and b.find("w:top", W_NS).attrib.get(f"{{{W_NS['w']}}}val") == "single"
        for b in tbl_borders
    )


def test_ieeetran_pdf_export_and_optional_preprint_stamp() -> None:
    paper_no_stamp = build_ieeetran_regression_manuscript(enable_preprint=False)
    pdf_bytes = export_paper_pdf(paper_no_stamp)
    assert pdf_bytes.startswith(b"%PDF")

    reader = PdfReader(io.BytesIO(pdf_bytes))
    assert len(reader.pages) >= 2
    box = reader.pages[0].mediabox
    assert abs(float(box.width) - 612.0) < 0.5
    assert abs(float(box.height) - 792.0) < 0.5

    p1_text = reader.pages[0].extract_text() or ""
    assert "AI Writes Faster Than Humans Can Review" in p1_text
    assert "Carnegie Mellon University" in p1_text
    assert "Abstract—" in p1_text
    assert "Index Terms" not in p1_text
    assert "Alice Chen is now at Example Labs" in p1_text
    assert "arXiv:" not in p1_text

    full_text = "\n".join((p.extract_text() or "") for p in reader.pages)
    assert "TABLE I:" in full_text
    assert "Fig. 1:" in full_text
    assert "Fig. 2:" in full_text
    assert "Data Availability." in full_text
    assert "APPENDIX A" in full_text.upper() or "Appendix A" in full_text
    assert "anonymized telemetry sharing" in full_text

    # With preprint overlay enabled, supplied arXiv stamp appears on page 1
    paper_with_stamp = build_ieeetran_regression_manuscript(enable_preprint=True)
    pdf_stamped = export_paper_pdf(paper_with_stamp)
    reader_stamped = PdfReader(io.BytesIO(pdf_stamped))
    p1_stamped_text = reader_stamped.pages[0].extract_text() or ""
    assert "arXiv:2607.01904v3" in p1_stamped_text
    assert "[cs.SE]" in p1_stamped_text


@pytest.mark.anyio
async def test_export_endpoints_accept_ieeetran_template() -> None:
    paper = build_ieeetran_regression_manuscript()
    app = _app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        docx_resp = await client.post(
            "/api/v1/exports/docx",
            json=paper.model_dump(mode="json"),
        )
        assert docx_resp.status_code == 200
        assert docx_resp.content[:2] == b"PK"

        pdf_resp = await client.post(
            "/api/v1/exports/pdf",
            json=paper.model_dump(mode="json"),
        )
        assert pdf_resp.status_code == 200
        assert pdf_resp.content.startswith(b"%PDF")
