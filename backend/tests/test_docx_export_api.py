"""DOCX export API tests that reopen the returned binary with python-docx."""

import asyncio
import copy
import json
from io import BytesIO
from pathlib import Path
from typing import Any

import httpx
import pytest
from docx import Document
from fastapi import FastAPI

from resbud_api.core.settings import Settings
from resbud_api.main import create_app

FIXTURES = Path(__file__).parent / "fixtures"
PAPER = json.loads((FIXTURES / "paper-draft.valid.json").read_text())


def _request(app: FastAPI, body: object) -> httpx.Response:
    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post("/api/v1/exports/docx", json=body)

    return asyncio.run(send_request())


def _app() -> FastAPI:
    return create_app(Settings(environment="test", _env_file=None))


def test_export_returns_reopenable_docx_in_paper_order_with_safe_headers() -> None:
    paper = copy.deepcopy(PAPER)
    paper["abstract"] = "First abstract line.\nSecond abstract line."
    paper["sections"].reverse()
    response = _request(_app(), paper)

    assert response.status_code == 200
    assert response.headers["content-type"] == (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    assert (
        response.headers["content-disposition"]
        == 'attachment; filename="resbud-example-study.docx"'
    )
    assert response.headers["x-request-id"]
    assert response.content.startswith(b"PK")

    document = Document(BytesIO(response.content))
    paragraphs = document.paragraphs
    texts = [paragraph.text for paragraph in paragraphs]
    assert texts == [
        "Example Study",
        "Abstract",
        "First abstract line.\nSecond abstract line.",
        "Keywords",
        "workflow, evaluation",
        "1. Results",
        "No measured results were supplied for this study. The analysis therefore reports no empirical values and specifies the evaluation protocol required to obtain them.",
        "2. Introduction",
        "A draft section.",
        "References",
        "[1] Example Author. (2025). Example title.",
    ]
    assert paragraphs[0].style.name == "Title"
    assert paragraphs[1].style.name == "Heading 1"
    assert paragraphs[5].style.name == "Heading 1"


def test_export_is_present_in_generated_openapi_contract() -> None:
    operation = _app().openapi()["paths"]["/api/v1/exports/docx"]["post"]

    assert operation["operationId"] == "exportDocx"
    assert (
        operation["responses"]["200"]["content"][
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ]["schema"]["format"]
        == "binary"
    )


def test_export_filename_strips_path_control_and_non_ascii_characters() -> None:
    paper = copy.deepcopy(PAPER)
    paper["title"] = '../Café "results"\r\n'

    response = _request(_app(), paper)

    assert response.status_code == 200
    assert (
        response.headers["content-disposition"] == 'attachment; filename="resbud-cafe-results.docx"'
    )
    assert "/" not in response.headers["content-disposition"]
    assert "\r" not in response.headers["content-disposition"]
    assert "\n" not in response.headers["content-disposition"]


def test_malformed_paper_is_rejected_with_stable_validation_error() -> None:
    paper = copy.deepcopy(PAPER)
    paper.pop("title")

    response = _request(_app(), paper)

    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"
    assert response.headers["x-request-id"] == response.json()["request_id"]


def test_document_generation_failure_returns_safe_stable_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import resbud_api.services.docx_export as exporter

    def fail(_paper: object) -> Any:
        raise RuntimeError("private document content or path")

    monkeypatch.setattr(exporter, "_create_document", fail)
    response = _request(_app(), PAPER)

    assert response.status_code == 500
    assert response.json()["code"] == "INTERNAL_ERROR"
    assert "private document content" not in response.text
    assert response.headers["x-request-id"] == response.json()["request_id"]


def test_oversized_export_is_rejected_with_safe_error(monkeypatch: pytest.MonkeyPatch) -> None:
    import resbud_api.services.docx_export as exporter

    monkeypatch.setattr(exporter, "MAX_EXPORT_BYTES", 1)
    response = _request(_app(), PAPER)

    assert response.status_code == 413
    assert response.json()["code"] == "INPUT_TOO_LARGE"


def test_export_renders_latex_equations_as_omml() -> None:
    import zipfile

    paper = copy.deepcopy(PAPER)
    paper["sections"][0]["content"] = (
        "Inline relation $E = mc^2$ in body.\n\n"
        r"$$\sigma = \sqrt{\frac{1}{N}\sum_{i=1}^N (x_i - \mu)^2}$$"
        "\n\nConcluded."
    )
    response = _request(_app(), paper)

    assert response.status_code == 200
    assert response.content.startswith(b"PK")

    with zipfile.ZipFile(BytesIO(response.content)) as z:
        xml = z.read("word/document.xml").decode("utf-8")
        assert "http://schemas.openxmlformats.org/officeDocument/2006/math" in xml
        assert "oMath" in xml


def test_docx_renders_declarative_chart_block() -> None:
    paper = copy.deepcopy(PAPER)
    paper["sections"][0]["content"] = (
        "Preliminary observation.\n\n"
        "```chart\n"
        "type: line\n"
        "title: Convergence Rate\n"
        "labels: [E1, E2, E3]\n"
        "values: [0.9, 0.4, 0.1]\n"
        "ylabel: Loss\n"
        "```\n\n"
        "Concluding observation."
    )
    response = _request(_app(), paper)

    assert response.status_code == 200
    assert response.content.startswith(b"PK")
    doc = Document(BytesIO(response.content))
    paragraphs = [p.text for p in doc.paragraphs]
    assert any("Convergence Rate" in p for p in paragraphs)


def test_two_column_academic_docx_export_structure() -> None:
    import zipfile

    paper = copy.deepcopy(PAPER)
    paper["page_layout"] = "two_column_academic"
    paper["author_info"] = "Dr. Jane Doe and Dr. John Smith"
    paper["affiliation"] = "Department of Computer Science, University of Technology"
    paper["keywords"] = ["Machine Learning", "Distributed Systems", "Parallel Computing"]
    paper["sections"].append(
        {
            "id": "methodology",
            "heading": "Methodology",
            "state": "draft",
            "content": (
                "We propose a novel framework for distributed processing.\n\n"
                r"$$\mathcal{L}_{total} = \alpha \mathcal{L}_{MSE} + \beta \mathcal{L}_{KL}$$"
                "\n\n"
                "| Node | Latency (ms) | Throughput (req/s) |\n"
                "| --- | --- | --- |\n"
                "| Worker-1 | 1.2 | 12500 |\n"
                "| Worker-2 | 1.5 | 11800 |\n"
            ),
        }
    )

    response = _request(_app(), paper)
    assert response.status_code == 200
    assert response.content.startswith(b"PK")

    # Verify OpenXML contains genuine two-column structure
    with zipfile.ZipFile(BytesIO(response.content)) as z:
        xml = z.read("word/document.xml").decode("utf-8")
        assert 'w:num="2"' in xml
        assert 'w:equalWidth="1"' in xml
        assert 'w:type w:val="continuous"' in xml

    # Verify document paragraphs
    doc = Document(BytesIO(response.content))
    texts = [p.text for p in doc.paragraphs]
    assert any("Dr. Jane Doe and Dr. John Smith" in t for t in texts)
    assert any("Department of Computer Science" in t for t in texts)
    assert any("Index Terms" in t for t in texts)
    assert any("Machine Learning" in t for t in texts)


def test_two_column_academic_docx_export_via_query_param() -> None:
    async def request_with_query() -> httpx.Response:
        transport = httpx.ASGITransport(app=_app(), raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post("/api/v1/exports/docx?layout=two_column_academic", json=PAPER)

    response = asyncio.run(request_with_query())
    assert response.status_code == 200
    import zipfile

    with zipfile.ZipFile(BytesIO(response.content)) as z:
        xml = z.read("word/document.xml").decode("utf-8")
        assert 'w:num="2"' in xml


def test_two_column_academic_docx_with_no_references() -> None:
    paper = copy.deepcopy(PAPER)
    paper["page_layout"] = "two_column_academic"
    paper["references"] = []
    response = _request(_app(), paper)
    assert response.status_code == 200
    doc = Document(BytesIO(response.content))
    assert len(doc.paragraphs) > 0


def test_docx_export_with_various_figure_formats() -> None:
    import base64

    from PIL import Image

    def _make_b64(fmt: str, mode: str = "RGB") -> str:
        im = Image.new(mode, (100, 80), color=(60, 120, 180))
        buf = BytesIO()
        im.save(buf, format=fmt)
        return (
            "data:image/"
            + fmt.lower()
            + ";base64,"
            + base64.b64encode(buf.getvalue()).decode("ascii")
        )

    png_b64 = _make_b64("PNG", "RGBA")
    webp_b64 = _make_b64("WEBP")
    bmp_b64 = _make_b64("BMP")

    paper = copy.deepcopy(PAPER)
    paper["sections"][0]["content"] = (
        "Multi-format image embedding in Word document:\n\n"
        f"![Figure 1: Transparent PNG]({png_b64}#placement=full_width)\n\n"
        f"![Figure 2: WebP Encoding]({webp_b64}#placement=column_width)\n\n"
        f"![Figure 3: Windows Bitmap]({bmp_b64})\n\n"
        "All figures rendered."
    )

    response = _request(_app(), paper)
    assert response.status_code == 200
    assert response.content.startswith(b"PK")

    doc = Document(BytesIO(response.content))
    texts = [p.text for p in doc.paragraphs]
    assert any("Figure 1: Transparent PNG" in t for t in texts)
    assert any("Figure 2: WebP Encoding" in t for t in texts)
    assert any("Figure 3: Windows Bitmap" in t for t in texts)

    # Test two-column DOCX with placement
    async def request_two_col() -> httpx.Response:
        transport = httpx.ASGITransport(app=_app(), raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post("/api/v1/exports/docx?layout=two_column_academic", json=paper)

    response_two_col = asyncio.run(request_two_col())
    assert response_two_col.status_code == 200
    assert response_two_col.content.startswith(b"PK")
    doc_two_col = Document(BytesIO(response_two_col.content))
    texts_two_col = [p.text for p in doc_two_col.paragraphs]
    assert any("Figure 1: Transparent PNG" in t for t in texts_two_col)
    assert any("Figure 2: WebP Encoding" in t for t in texts_two_col)
    assert any("Figure 3: Windows Bitmap" in t for t in texts_two_col)


def test_docx_export_review_notes_appendix_disabled_strips_editorial_notes() -> None:
    paper = copy.deepcopy(PAPER)
    paper["sections"][0]["content"] = (
        "State of the art benchmark [1] within interval [0, 1].\n\n"
        "[Note: Specific experimental results were not provided in the prompt.]\n\n"
        "[Methodological Scope Note: Further empirical expansion is constrained due to lack of dataset.]\n\n"
        "The experimental evaluation has not yet been conducted."
    )

    async def request_no_notes() -> httpx.Response:
        transport = httpx.ASGITransport(app=_app(), raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post(
                "/api/v1/exports/docx?include_review_notes_appendix=false", json=paper
            )

    response = asyncio.run(request_no_notes())
    assert response.status_code == 200
    doc = Document(BytesIO(response.content))
    all_text = " ".join(p.text for p in doc.paragraphs)

    assert "Specific experimental results were not provided" not in all_text
    assert "Further empirical expansion is constrained" not in all_text
    assert "Author Review Notes" not in all_text
    assert "[1]" in all_text
    assert "[0, 1]" in all_text
    assert "The experimental evaluation has not yet been conducted." in all_text


def test_docx_export_review_notes_appendix_enabled_adds_appendix() -> None:
    paper = copy.deepcopy(PAPER)
    paper["review_warnings"] = [
        {
            "code": "MISSING_RESULTS",
            "severity": "warning",
            "message": "Empirical validation dataset was not provided.",
            "section_id": paper["sections"][0]["id"],
        }
    ]
    paper["sections"][0]["content"] = (
        "Citing reference [1].\n\n"
        "[Note: Specific experimental results were not provided in the prompt.]\n\n"
        "Standard narrative."
    )

    async def request_with_notes() -> httpx.Response:
        transport = httpx.ASGITransport(app=_app(), raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post(
                "/api/v1/exports/docx?include_review_notes_appendix=true", json=paper
            )

    response = asyncio.run(request_with_notes())
    assert response.status_code == 200
    doc = Document(BytesIO(response.content))
    all_text = " ".join(p.text for p in doc.paragraphs)

    assert "Author Review Notes" in all_text
    assert "Empirical validation dataset was not provided." in all_text
    assert "Specific experimental results were not provided" in all_text


def test_docx_export_honors_explicit_layout_override_on_ieee_conference() -> None:
    """DEF-004: Explicit ?layout=single_column must override ieee_conference two-column default."""
    import xml.etree.ElementTree as ET
    import zipfile

    paper = copy.deepcopy(PAPER)
    paper["document_template"] = "ieee_conference"
    paper["page_layout"] = "two_column_academic"

    async def req(query: str) -> httpx.Response:
        transport = httpx.ASGITransport(app=_app(), raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post(f"/api/v1/exports/docx{query}", json=paper)

    resp_single = asyncio.run(req("?layout=single_column"))
    resp_two = asyncio.run(req("?layout=two_column_academic"))
    assert resp_single.status_code == 200
    assert resp_two.status_code == 200

    with zipfile.ZipFile(BytesIO(resp_single.content)) as z_single:
        xml_single = z_single.read("word/document.xml")
    with zipfile.ZipFile(BytesIO(resp_two.content)) as z_two:
        xml_two = z_two.read("word/document.xml")

    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    cols_single = ET.fromstring(xml_single).findall(".//w:cols", ns)
    cols_two = ET.fromstring(xml_two).findall(".//w:cols", ns)
    assert all(c.attrib.get(f"{{{ns['w']}}}num", "1") == "1" for c in cols_single)
    assert any(c.attrib.get(f"{{{ns['w']}}}num") == "2" for c in cols_two)


def test_docx_fixed_layout_tables_post_equation_period_inline_headings_and_tab_math_repair() -> (
    None
):
    """DEF-005/DEF-006/DEF-012: Verify fixed-width tables, prose cleanup, heading split, and tab math."""
    import xml.etree.ElementTree as ET
    import zipfile

    paper = copy.deepcopy(PAPER)
    paper["document_template"] = "ieee_conference"
    paper["sections"][0]["content"] = (
        "Angle metric $	heta = 0.5$ is defined below:\n\n"
        "$$x = y + z$$\n\n"
        ". Where x denotes baseline score. ### Model Pipeline The pipeline runs locally.\n\n"
        "| Method | Accuracy | Description |\n"
        "| --- | --- | --- |\n"
        "| Proposed | 0.91 | Hybrid dense-sparse fusion pipeline with reciprocal rank aggregation |"
    )

    async def req() -> httpx.Response:
        transport = httpx.ASGITransport(app=_app(), raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post("/api/v1/exports/docx", json=paper)

    resp = asyncio.run(req())
    assert resp.status_code == 200

    with zipfile.ZipFile(BytesIO(resp.content)) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))

    ns = {
        "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
        "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    }
    full_text = "".join(root.itertext())
    assert ". Where x" not in full_text
    assert "###" not in full_text
    assert "$" not in full_text
    assert len(root.findall(".//m:oMath", ns)) >= 2
    layouts = root.findall(".//w:tblLayout", ns)
    assert layouts and all(el.attrib.get(f"{{{ns['w']}}}type") == "fixed" for el in layouts)


def test_docx_titles_and_headings_are_times_new_roman() -> None:
    """Verify that titles, headings, and document defaults explicitly enforce Times New Roman."""
    import xml.etree.ElementTree as ET
    import zipfile

    paper = copy.deepcopy(PAPER)
    paper["sections"][0]["content"] = (
        "Introductory paragraph.\n\n"
        "### First Subheading\n\n"
        "Subsection details.\n\n"
        "#### Sub-subsection Level 3\n\n"
        "Detailed sub-subsection."
    )

    for layout in ["single_column", "two_column_academic"]:
        paper["page_layout"] = layout
        response = _request(_app(), paper)
        assert response.status_code == 200

        doc = Document(BytesIO(response.content))
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}

        # 1. Check styles and docDefaults
        with zipfile.ZipFile(BytesIO(response.content)) as archive:
            styles_xml = archive.read("word/styles.xml")
            styles_tree = ET.fromstring(styles_xml)
            dd_fonts = styles_tree.find(".//w:docDefaults//w:rFonts", ns)
            assert dd_fonts is not None
            assert dd_fonts.attrib.get(f"{{{ns['w']}}}ascii") == "Times New Roman"

            # Verify no theme font attributes remain on Heading styles
            for style in styles_tree.findall(".//w:style", ns):
                style_id = style.attrib.get(f"{{{ns['w']}}}styleId", "")
                if any(h in style_id for h in ["Heading", "Title"]):
                    rFonts = style.find(".//w:rFonts", ns)
                    if rFonts is not None:
                        assert f"{{{ns['w']}}}asciiTheme" not in rFonts.attrib
                        assert rFonts.attrib.get(f"{{{ns['w']}}}ascii") == "Times New Roman"

        # 2. Check title paragraph runs
        title_p = [
            p
            for p in doc.paragraphs
            if p.style.name.startswith("Title") or p.text == paper["title"]
        ][0]
        for run in title_p.runs:
            assert run.font.name == "Times New Roman"
            rFonts = run._r.find(
                r"{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rPr/{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rFonts"
            )
            assert rFonts is not None
            assert (
                rFonts.get(r"{http://schemas.openxmlformats.org/wordprocessingml/2006/main}ascii")
                == "Times New Roman"
            )

        # 3. Check heading paragraph runs (H1, H2, H3)
        headings = [p for p in doc.paragraphs if p.style.name.startswith("Heading")]
        assert len(headings) >= 3
        for h in headings:
            for run in h.runs:
                assert run.font.name == "Times New Roman"
                rFonts = run._r.find(
                    r"{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rPr/{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rFonts"
                )
                assert rFonts is not None
                assert (
                    rFonts.get(
                        r"{http://schemas.openxmlformats.org/wordprocessingml/2006/main}ascii"
                    )
                    == "Times New Roman"
                )
