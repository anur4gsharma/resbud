"""End-to-End 10-Fixture Scientific Figure Pipeline QA Suite."""

from __future__ import annotations

import base64
import io
import zipfile

from PIL import Image, ImageDraw
from pypdf import PdfReader

from resbud_api.domain.models import PaperDraft, PaperSection, StructuredFigure
from resbud_api.services.chart_generator import render_academic_chart_from_spec
from resbud_api.services.docx_export import export_paper_docx
from resbud_api.services.figure_analyzer import analyze_figures
from resbud_api.services.figure_distributor import distribute_and_reindex_figures
from resbud_api.services.figure_planner import plan_figure_placements
from resbud_api.services.image_processor import process_image_for_document
from resbud_api.services.pdf_export import export_paper_pdf


def _make_data_uri(
    width: int,
    height: int,
    fmt: str = "PNG",
    color: tuple[int, int, int] = (30, 90, 150),
    border_pad: int = 0,
) -> str:
    img = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    x0, y0 = border_pad, border_pad
    x1, y1 = max(x0 + 10, width - border_pad - 1), max(y0 + 10, height - border_pad - 1)
    draw.rectangle([x0, y0, x1, y1], outline=color, width=3)
    draw.line([x0, y0, x1, y1], fill=color, width=2)
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    mime = {
        "PNG": "image/png",
        "JPEG": "image/jpeg",
        "WEBP": "image/webp",
    }[fmt]
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _count_docx_media(docx_bytes: bytes) -> int:
    with zipfile.ZipFile(io.BytesIO(docx_bytes), "r") as zf:
        return sum(1 for name in zf.namelist() if name.startswith("word/media/"))


def _extract_docx_text(docx_bytes: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(docx_bytes), "r") as zf:
        return zf.read("word/document.xml").decode("utf-8", errors="ignore")


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def test_fixture_1_single_architecture_image() -> None:
    fig = StructuredFigure(
        id="FIG-A1001",
        filename="system_architecture.png",
        caption="Overview of the proposed system architecture.",
        description="Broad end-to-end architecture diagram of the system.",
        category="architecture_diagram",
        data_uri=_make_data_uri(1000, 500, "PNG"),
    )
    analyzed = analyze_figures([fig], available_sections=["introduction", "methodology", "results"])
    planned = plan_figure_placements(
        analyzed,
        ["introduction", "methodology", "results"],
        document_template="ieeetran_research_article",
    )
    assert planned[0].figure_id == "FIG-A1001"
    assert planned[0].asset_id is not None and planned[0].asset_id.startswith("ASSET-")
    assert planned[0].width == 1000 and planned[0].height == 500
    assert planned[0].column_span == "full_width"
    assert planned[0].caption.startswith("Fig. 1: ")

    draft = PaperDraft(
        schema_version=1,
        title="Single Architecture Fixture",
        abstract="We evaluate a unified architecture.",
        keywords=["architecture"],
        document_template="ieeetran_research_article",
        page_layout="two_column_academic",
        sections=[
            PaperSection(
                id="methodology",
                heading="Methodology",
                content="The pipeline connects ingestion to inference.\n\n<!-- FIG_ANCHOR: FIG-A1001 -->\n\nAs shown in FIG-A1001, latency remains bounded.",
                state="draft",
            )
        ],
        references=[],
        review_warnings=[],
        figures=planned,
    )
    distributed = distribute_and_reindex_figures(draft)
    sec_text = distributed.sections[0].content
    assert "FIG_ANCHOR" not in sec_text
    assert "Fig. 1" in sec_text
    assert "![Fig. 1: Overview of the proposed system architecture.](FIG-A1001)" in sec_text

    docx_bytes = export_paper_docx(distributed)
    pdf_bytes = export_paper_pdf(distributed)
    assert _count_docx_media(docx_bytes) == 1
    assert "Fig. 1:" in _extract_pdf_text(pdf_bytes)


def test_fixture_2_two_unrelated_images_different_sections() -> None:
    figs = [
        StructuredFigure(
            id="FIG-B2001",
            filename="pipeline_flowchart.png",
            caption="Data processing flowchart.",
            category="flowchart",
            data_uri=_make_data_uri(600, 450, "PNG"),
        ),
        StructuredFigure(
            id="FIG-B2002",
            filename="accuracy_plot.png",
            caption="Accuracy across epochs.",
            category="graph",
            data_uri=_make_data_uri(600, 450, "PNG", color=(190, 60, 40)),
        ),
    ]
    analyzed = analyze_figures(figs, available_sections=["methodology", "results"])
    planned = plan_figure_placements(
        analyzed, ["methodology", "results"], "ieeetran_research_article"
    )
    assert planned[0].related_section == "methodology"
    assert planned[1].related_section == "results"
    assert planned[0].figure_order == 1 and planned[1].figure_order == 2


def test_fixture_3_four_images_distributed_across_sections() -> None:
    figs = [
        StructuredFigure(
            id=f"FIG-C300{i}",
            filename=f"fig_{i}_{'flowchart' if i <= 2 else 'benchmark'}.png",
            caption=f"Metric or workflow {i}.",
            category="flowchart" if i <= 2 else "experimental_result",
            data_uri=_make_data_uri(640, 420, "PNG", color=(20 * i, 80, 140)),
        )
        for i in range(1, 5)
    ]
    analyzed = analyze_figures(figs, available_sections=["methodology", "results"])
    planned = plan_figure_placements(
        analyzed, ["methodology", "results"], "ieeetran_research_article"
    )
    assert [f.figure_order for f in planned] == [1, 2, 3, 4]
    assert [f.related_section for f in planned] == [
        "methodology",
        "methodology",
        "results",
        "results",
    ]


def test_fixture_4_eight_images_sequential_and_reordered() -> None:
    figs = [
        StructuredFigure(
            id=f"FIG-D400{i}",
            filename=f"item_{i}.png",
            caption=f"Analytical visualization {i}.",
            category="flowchart" if i <= 4 else "graph",
            figure_order=i,
            data_uri=_make_data_uri(500, 350, "PNG", color=(15 * i, 60, 120)),
        )
        for i in range(1, 9)
    ]
    draft = PaperDraft(
        schema_version=1,
        title="Eight Figure Long Paper",
        abstract="Eight sequential figures.",
        keywords=["scale"],
        document_template="ieeetran_research_article",
        page_layout="two_column_academic",
        sections=[
            PaperSection(
                id="methodology",
                heading="Methodology",
                content=(
                    "First we inspect Fig. 1 and Fig. 2.\n\n"
                    "![Fig. 1: Analytical visualization 1.](FIG-D4001)\n\n"
                    "![Fig. 2: Analytical visualization 2.](FIG-D4002)\n\n"
                    "![Fig. 3: Analytical visualization 3.](FIG-D4003)\n\n"
                    "![Fig. 4: Analytical visualization 4.](FIG-D4004)"
                ),
                state="draft",
            ),
            PaperSection(
                id="results",
                heading="Results",
                content=(
                    "Next we evaluate Fig. 5 through Fig. 8.\n\n"
                    "![Fig. 5: Analytical visualization 5.](FIG-D4005)\n\n"
                    "![Fig. 6: Analytical visualization 6.](FIG-D4006)\n\n"
                    "![Fig. 7: Analytical visualization 7.](FIG-D4007)\n\n"
                    "![Fig. 8: Analytical visualization 8.](FIG-D4008)"
                ),
                state="draft",
            ),
        ],
        references=[],
        review_warnings=[],
        figures=figs,
    )
    distributed = distribute_and_reindex_figures(draft)
    assert [f.figure_order for f in (distributed.figures or [])] == list(range(1, 9))
    assert all(
        f.caption.startswith(f"Fig. {idx}: ") for idx, f in enumerate(distributed.figures or [], 1)
    )

    # Reorder: swap Fig. 1 and Fig. 2 in the markdown and verify prose updates cleanly
    swapped_sec = distributed.sections[0].content.replace(
        "![Fig. 1: Analytical visualization 1.](FIG-D4001)\n\n![Fig. 2: Analytical visualization 2.](FIG-D4002)",
        "![Fig. 2: Analytical visualization 2.](FIG-D4002)\n\n![Fig. 1: Analytical visualization 1.](FIG-D4001)",
    )
    reordered = distribute_and_reindex_figures(
        distributed.model_copy(
            update={
                "sections": [
                    distributed.sections[0].model_copy(update={"content": swapped_sec}),
                    distributed.sections[1],
                ]
            }
        )
    )
    by_id = {f.id: f for f in (reordered.figures or [])}
    assert by_id["FIG-D4002"].figure_order == 1
    assert by_id["FIG-D4001"].figure_order == 2


def test_fixture_5_and_6_wide_landscape_and_portrait_photo() -> None:
    wide_uri = _make_data_uri(1800, 600, "PNG", border_pad=120)
    portrait_uri = _make_data_uri(600, 900, "JPEG", color=(90, 50, 30))

    figs = analyze_figures(
        [
            StructuredFigure(
                id="FIG-WIDE1",
                filename="wide_diagram.png",
                caption="Wide multi-stage architecture.",
                category="architecture_diagram",
                data_uri=wide_uri,
            ),
            StructuredFigure(
                id="FIG-PORT1",
                filename="lab_setup.jpg",
                caption="Experimental hardware apparatus.",
                category="photograph",
                data_uri=portrait_uri,
            ),
        ],
        available_sections=["methodology", "results"],
    )
    assert figs[0].column_span == "full_width"
    assert figs[1].column_span == "column_width"

    # Verify whitespace trimming + aspect ratio preservation in image_processor
    raw_wide = base64.b64decode(wide_uri.split("base64,", 1)[1])
    proc_wide = process_image_for_document(raw_wide, max_width_pt=514.0, max_height_pt=400.0)
    assert proc_wide is not None
    _, w_pt, h_pt = proc_wide
    assert w_pt <= 514.0 and h_pt <= 400.0 and w_pt > 400.0

    raw_port = base64.b64decode(portrait_uri.split("base64,", 1)[1])
    proc_port = process_image_for_document(raw_port, max_width_pt=251.0, max_height_pt=320.0)
    assert proc_port is not None
    _, pw_pt, ph_pt = proc_port
    assert pw_pt <= 251.0 and ph_pt <= 320.0 and ph_pt > pw_pt


def test_fixture_7_and_8_multipanel_and_benchmark_charts() -> None:
    single_spec = """
type: line
xlabel: Review Cycle (Weeks)
ylabel: PRs Reviewed per Dev
labels: [W1, W2, W3, W4]
series: [{"name": "Baseline", "values": [4.1, 4.3, 4.2, 4.4]}, {"name": "2x Mandate", "values": [4.2, 5.1, 6.4, 7.2]}]
"""
    png_single = render_academic_chart_from_spec(single_spec, fmt="png", full_width=False)
    svg_single = render_academic_chart_from_spec(single_spec, fmt="svg", full_width=False)
    assert png_single is not None and png_single[:4] == b"\x89PNG"
    assert svg_single is not None and b"<svg" in svg_single

    multipanel_spec = """
full_width: true
panels: [{"type": "bar", "panel_title": "Throughput", "labels": ["T1", "T2", "T3"], "values": [12.4, 18.9, 24.1], "ylabel": "Tasks/wk"}, {"type": "line", "panel_title": "Defect Rate", "labels": ["T1", "T2", "T3"], "values": [1.8, 2.4, 3.1], "ylabel": "Defects (%)"}]
"""
    png_multi = render_academic_chart_from_spec(multipanel_spec, fmt="png", full_width=True)
    assert png_multi is not None and png_multi[:4] == b"\x89PNG"
    with Image.open(io.BytesIO(png_multi)) as img:
        assert img.width > img.height * 1.8


def test_fixture_9_and_10_long_caption_and_mixed_png_jpg_webp() -> None:
    long_caption = (
        "Longitudinal comparison of pull-request review latency, median diff size, "
        "rework probability, and post-merge defect incidence across senior and junior cohorts "
        "before and after mandate enforcement with 95% confidence intervals."
    )
    figs = [
        StructuredFigure(
            id="FIG-MIX1",
            filename="panel_a.png",
            caption=long_caption,
            category="graph",
            related_section="results",
            data_uri=_make_data_uri(600, 400, "PNG"),
        ),
        StructuredFigure(
            id="FIG-MIX2",
            filename="photo_b.jpg",
            caption="Hardware testbed photograph.",
            category="photograph",
            related_section="methodology",
            data_uri=_make_data_uri(600, 400, "JPEG", color=(120, 70, 40)),
        ),
        StructuredFigure(
            id="FIG-MIX3",
            filename="ui_c.webp",
            caption="Interactive review interface.",
            category="screenshot",
            related_section="results",
            data_uri=_make_data_uri(500, 700, "WEBP", color=(40, 120, 80)),
        ),
    ]
    draft = PaperDraft(
        schema_version=1,
        title="Mixed Formats and Long Caption Verification",
        abstract="Testing PNG, JPEG, and WebP rendering.",
        keywords=["formats"],
        document_template="ieeetran_research_article",
        page_layout="two_column_academic",
        sections=[
            PaperSection(
                id="methodology",
                heading="Methodology",
                content="Hardware details.\n\n![Hardware testbed photograph.](FIG-MIX2)",
                state="draft",
            ),
            PaperSection(
                id="results",
                heading="Results",
                content="Metrics and interface.\n\n![Long caption](FIG-MIX1)\n\n![UI](FIG-MIX3)",
                state="draft",
            ),
        ],
        references=[],
        review_warnings=[],
        figures=figs,
    )
    distributed = distribute_and_reindex_figures(draft)
    docx_bytes = export_paper_docx(distributed)
    pdf_bytes = export_paper_pdf(distributed)
    assert _count_docx_media(docx_bytes) == 3
    pdf_text = _extract_pdf_text(pdf_bytes)
    assert "Fig. 1:" in pdf_text
    assert "Fig. 2:" in pdf_text
    assert "Fig. 3:" in pdf_text


def test_parse_markdown_blocks_handles_non_standalone_image_lines_without_hanging() -> None:
    """Lines starting with '![' that have trailing prose or unclosed brackets must not hang."""
    from resbud_api.services.markdown_renderer import (
        FigureBlock,
        ParagraphBlock,
        parse_markdown_blocks,
    )

    blocks = parse_markdown_blocks("![Fig. 1](fig_1) shows the result.\n\n![unclosed bracket")
    assert any(isinstance(b, FigureBlock) and b.src == "fig_1" for b in blocks)
    assert any(isinstance(b, ParagraphBlock) for b in blocks)
