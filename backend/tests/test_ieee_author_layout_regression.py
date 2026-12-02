"""Regression tests for exact ASEP 2 RP.docx-aligned IEEE author block rendering in DOCX and PDF."""

from __future__ import annotations

from io import BytesIO

import pypdf
import pytest
from docx import Document

from resbud_api.domain.models import (
    AuthorAffiliation,
    AuthorMetadata,
    PaperDraft,
    PaperSection,
)
from resbud_api.services.docx_export import export_paper_docx
from resbud_api.services.pdf_export import export_paper_pdf
from resbud_api.templates.ieee_conference import calculate_ieee_author_grid


def _build_authors_and_affiliations(
    count: int,
    *,
    shared_affiliation: bool = False,
    omit_optional: bool = False,
    long_metadata: bool = False,
) -> tuple[list[AuthorMetadata], list[AuthorAffiliation]]:
    aff_1 = AuthorAffiliation(
        id="aff_1",
        department=(
            "Department of Computer Science, Artificial Intelligence, and Distributed Systems Engineering"
            if long_metadata
            else "Computer Engineering (Software Engineering)"
        ),
        institution=(
            "Vishwakarma Institute of Technology and Advanced Interdisciplinary Research Center"
            if long_metadata
            else "Vishwakarma Institute of Technology"
        ),
        city="Pune",
        state="Maharashtra",
        country="India",
    )
    aff_2 = AuthorAffiliation(
        id="aff_2",
        department="Electronics and Telecommunications Engineering",
        institution="Vishwakarma Institute of Technology",
        city="Pune",
        state="Maharashtra",
        country="India",
    )
    affiliations = [aff_1] if shared_affiliation else [aff_1, aff_2]

    authors: list[AuthorMetadata] = []
    for i in range(1, count + 1):
        name = (
            f"Dr. Alexandros Papadopoulos-Venkateshwaran {i}"
            if long_metadata
            else f"Author Name {i}"
        )
        aff_id = "aff_1" if (shared_affiliation or i < count) else "aff_2"
        authors.append(
            AuthorMetadata(
                id=f"a{i}",
                name=name,
                order=i,
                role_or_title=None
                if omit_optional
                else ("Project Guide" if i == count else "B. Tech Scholar"),
                affiliation_ids=[aff_id],
                email=None if omit_optional else f"author{i}@vit.edu",
            )
        )
    return authors, affiliations


def _make_paper(
    authors: list[AuthorMetadata],
    affiliations: list[AuthorAffiliation],
    *,
    template: str = "ieee_conference",
    layout: str = "two_column_academic",
) -> PaperDraft:
    return PaperDraft(
        schema_version=1,
        title="Smart Desk-Mounted Posture Monitoring and Advisory System",
        abstract="Prolonged sitting with incorrect posture is a common concern in desk-based working environments.",
        keywords=["human pose estimation", "mediapipe pose"],
        document_template=template,
        page_layout=layout,
        authors=authors,
        affiliations=affiliations,
        sections=[
            PaperSection(
                id="introduction",
                heading="Introduction",
                content="Prolonged sitting in an incorrect posture is a common concern.",
                state="draft",
            )
        ],
        references=[],
        review_warnings=[],
    )


@pytest.mark.parametrize("author_count", [1, 2, 3, 4, 5, 6, 8])
def test_responsive_author_grid_docx_and_pdf(author_count: int) -> None:
    """DOCX and PDF render 1, 2, 3, 4, 5, 6, and 8 authors in balanced centered rows."""
    authors, affiliations = _build_authors_and_affiliations(author_count)
    paper = _make_paper(authors, affiliations)
    expected_grid = calculate_ieee_author_grid(author_count)
    max_cols = max(expected_grid)

    docx_bytes = export_paper_docx(paper)
    doc = Document(BytesIO(docx_bytes))
    assert len(doc.tables) == len(expected_grid)

    expected_col_w = int(10440 / max_cols)
    seen_numbers: list[str] = []
    for row_idx, expected_cols in enumerate(expected_grid):
        tbl = doc.tables[row_idx]
        assert len(tbl.rows) == 1
        assert len(tbl.columns) == expected_cols

        tbl_xml = tbl._tbl.xml
        assert 'w:val="center"' in tbl_xml
        expected_tbl_w = expected_col_w * expected_cols
        assert f'w:w="{expected_tbl_w}"' in tbl_xml

        for cell in tbl.rows[0].cells:
            assert f'w:w="{expected_col_w}"' in cell._tc.xml
            non_empty_paras = [p.text.strip() for p in cell.paragraphs if p.text.strip()]
            assert len(non_empty_paras) == 6
            seen_numbers.append(non_empty_paras[0].split()[0])

    assert seen_numbers == [str(i) for i in range(1, author_count + 1)]

    pdf_bytes = export_paper_pdf(paper)
    pdf_text = "\n".join(
        page.extract_text() or "" for page in pypdf.PdfReader(BytesIO(pdf_bytes)).pages
    )
    for i in range(1, author_count + 1):
        assert f"Author Name {i}" in pdf_text
        assert f"author{i}@vit.edu" in pdf_text
    assert "Pune, Maharashtra, India" in pdf_text


def test_shared_affiliation_and_missing_optional_fields() -> None:
    """Shared affiliations and missing optional email/designation omit empty lines and placeholders."""
    authors, affiliations = _build_authors_and_affiliations(
        5, shared_affiliation=True, omit_optional=True
    )
    paper = _make_paper(authors, affiliations)

    docx_bytes = export_paper_docx(paper)
    doc = Document(BytesIO(docx_bytes))
    assert len(doc.tables) == 2
    assert len(doc.tables[0].columns) == 3
    assert len(doc.tables[1].columns) == 2

    all_cell_text = "\n".join(
        p.text for tbl in doc.tables for cell in tbl.rows[0].cells for p in cell.paragraphs
    )
    assert "Unresolved Affiliation" not in all_cell_text
    for tbl in doc.tables:
        for cell in tbl.rows[0].cells:
            paras = [p.text.strip() for p in cell.paragraphs]
            assert all(paras), "Author block cells must not contain empty paragraphs"
            assert len(paras) == 4  # Author name, Dept, Institution, City/State/Country

    pdf_bytes = export_paper_pdf(paper)
    pdf_text = "\n".join(
        page.extract_text() or "" for page in pypdf.PdfReader(BytesIO(pdf_bytes)).pages
    )
    assert "Unresolved Affiliation" not in pdf_text
    assert "Pune, Maharashtra, India" in pdf_text


def test_long_metadata_and_single_column_consistency() -> None:
    """Long names/departments/institutions and single-column exports render cleanly in DOCX and PDF."""
    authors, affiliations = _build_authors_and_affiliations(5, long_metadata=True)
    for layout, template in [
        ("two_column_academic", "ieee_conference"),
        ("single_column", "default"),
    ]:
        paper = _make_paper(authors, affiliations, template=template, layout=layout)
        docx_bytes = export_paper_docx(paper, layout=layout, template_id=template)
        doc = Document(BytesIO(docx_bytes))
        assert len(doc.tables) >= 2
        assert len(doc.tables[0].columns) == 3
        assert len(doc.tables[1].columns) == 2

        pdf_bytes = export_paper_pdf(paper, layout=layout, template_id=template)
        pdf_text = " ".join(
            (page.extract_text() or "") for page in pypdf.PdfReader(BytesIO(pdf_bytes)).pages
        )
        norm_pdf = " ".join(pdf_text.split())
        assert "Alexandros Papadopoulos-Venkateshwaran 1" in norm_pdf
        assert "Alexandros Papadopoulos-Venkateshwaran 5" in norm_pdf
        assert "Pune, Maharashtra, India" in norm_pdf
