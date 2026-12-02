"""Dedicated ReportLab PDF renderer for the IEEEtran Two-Column Research Paper format.

Reproduces the measured geometry, typography, column-1 abstract placement, small-caps
headings, run-in subheadings, Computer Modern mathematics, booktabs statistical tables,
unruled 8pt footnotes, publication statements, references, appendices, and optional
arXiv preprint stamp of ``2607.01904v3.pdf``.
"""

from __future__ import annotations

import html
import io
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    FrameBreak,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
)

from resbud_api.core.errors import ResbudError
from resbud_api.domain.models import PaperDraft
from resbud_api.services.docx_footnotes import format_preprint_stamp_text, to_small_caps_source
from resbud_api.services.markdown_renderer import (
    _render_figure_src_to_pdf,
    _render_table_to_pdf,
    clean_heading_text,
    extract_markdown_footnotes,
    parse_markdown_blocks,
    render_blocks_to_pdf,
    setup_reportlab_academic_fonts,
)
from resbud_api.services.reference_engine import format_ieee_reference_segments
from resbud_api.templates.ieeetran_research_article import (
    IEEETRAN_TEMPLATE_ID,
    build_ieeetran_author_block,
    format_ieeetran_appendix_heading,
    format_ieeetran_heading_1,
    is_appendix_section,
)

# Measured coordinates in PostScript points (1 in = 72 pt) from 2607.01904v3.pdf
_PAGE_W, _PAGE_H = letter  # 612 x 792 pt
_MARGIN_LR = 48.96
_MARGIN_TOP = 52.0
_MARGIN_BOTTOM = 54.0
_GUTTER = 11.96
_TEXT_W = _PAGE_W - 2.0 * _MARGIN_LR  # 514.08 pt
_TEXT_H = _PAGE_H - _MARGIN_TOP - _MARGIN_BOTTOM  # 686.0 pt
_COL_W = (_TEXT_W - _GUTTER) / 2.0  # 251.06 pt
_COL1_X = _MARGIN_LR
_COL2_X = _MARGIN_LR + _COL_W + _GUTTER  # 311.98 pt
_PAGE_NUM_Y = 35.12


def _to_small_caps_html(raw_text: str, base_pt: float = 10.0, sc_pt: float = 8.0) -> str:
    """Convert heading text into ReportLab HTML with explicit 10pt/8pt true small-caps scaling."""
    sc_source = to_small_caps_source(raw_text)
    parts: list[str] = []
    for ch in sc_source:
        esc = html.escape(ch)
        if ch.islower():
            parts.append(f'<font size="{sc_pt:.1f}">{esc.upper()}</font>')
        else:
            parts.append(esc)
    return "".join(parts)


def _create_ieeetran_styles() -> dict[str, ParagraphStyle]:
    """Create exact ParagraphStyle dictionary matching 2607.01904v3.pdf measurements."""
    sample = getSampleStyleSheet()
    font_name = setup_reportlab_academic_fonts()
    if font_name == "AcademicSerif":
        bold_font = "AcademicSerif-Bold"
        italic_font = "AcademicSerif-Italic"
        bold_italic_font = "AcademicSerif-BoldItalic"
    else:
        bold_font = "Times-Bold"
        italic_font = "Times-Italic"
        bold_italic_font = "Times-BoldItalic"

    return {
        "Title": ParagraphStyle(
            "IEEEtranTitle",
            parent=sample["Normal"],
            fontName=font_name,  # Regular weight, NOT bold
            fontSize=24.0,
            leading=28.0,
            alignment=1,
            spaceBefore=0,
            spaceAfter=12,
            textColor=colors.black,
        ),
        "Author": ParagraphStyle(
            "IEEEtranAuthor",
            parent=sample["Normal"],
            fontName=font_name,
            fontSize=11.0,
            leading=13.5,
            alignment=1,
            spaceBefore=0,
            spaceAfter=3,
            textColor=colors.black,
        ),
        "Affiliation": ParagraphStyle(
            "IEEEtranAffiliation",
            parent=sample["Normal"],
            fontName=font_name,
            fontSize=10.0,
            leading=12.0,
            alignment=1,
            spaceBefore=0,
            spaceAfter=0,
            textColor=colors.black,
        ),
        "AbstractBody": ParagraphStyle(
            "IEEEtranAbstractBody",
            parent=sample["Normal"],
            fontName=bold_font,
            fontSize=9.0,
            leading=10.0,
            alignment=4,
            firstLineIndent=10.0,
            spaceBefore=0,
            spaceAfter=10,
            textColor=colors.black,
        ),
        "Keywords": ParagraphStyle(
            "IEEEtranKeywords",
            parent=sample["Normal"],
            fontName=bold_font,
            fontSize=9.0,
            leading=10.0,
            alignment=4,
            firstLineIndent=10.0,
            spaceBefore=0,
            spaceAfter=10,
            textColor=colors.black,
        ),
        "Heading1": ParagraphStyle(
            "IEEEtranH1",
            parent=sample["Normal"],
            fontName=font_name,  # Regular weight small caps
            fontSize=10.0,
            leading=12.0,
            alignment=1,
            spaceBefore=12,
            spaceAfter=5,
            keepWithNext=True,
            textColor=colors.black,
        ),
        "Heading2": ParagraphStyle(
            "IEEEtranH2",
            parent=sample["Normal"],
            fontName=italic_font,
            fontSize=10.0,
            leading=12.0,
            alignment=0,
            spaceBefore=10,
            spaceAfter=4,
            keepWithNext=True,
            textColor=colors.black,
        ),
        "Heading3": ParagraphStyle(
            "IEEEtranH3",
            parent=sample["Normal"],
            fontName=italic_font,
            fontSize=10.0,
            leading=12.0,
            alignment=0,
            firstLineIndent=20.0,
            spaceBefore=4,
            spaceAfter=2,
            keepWithNext=True,
            textColor=colors.black,
        ),
        "Body": ParagraphStyle(
            "IEEEtranBody",
            parent=sample["Normal"],
            fontName=font_name,
            fontSize=10.0,
            leading=12.0,
            alignment=4,
            firstLineIndent=10.0,
            spaceBefore=0,
            spaceAfter=0.5,
            textColor=colors.black,
        ),
        "BodyRunIn": ParagraphStyle(
            "IEEEtranBodyRunIn",
            parent=sample["Normal"],
            fontName=font_name,
            fontSize=10.0,
            leading=12.0,
            alignment=4,
            firstLineIndent=20.0,
            spaceBefore=3,
            spaceAfter=0.5,
            textColor=colors.black,
        ),
        "ListItem": ParagraphStyle(
            "IEEEtranListItem",
            parent=sample["Normal"],
            fontName=font_name,
            fontSize=10.0,
            leading=12.0,
            alignment=4,
            leftIndent=14.0,
            firstLineIndent=-8.0,
            spaceAfter=1.5,
            textColor=colors.black,
        ),
        "Blockquote": ParagraphStyle(
            "IEEEtranBlockquote",
            parent=sample["Normal"],
            fontName=italic_font,
            fontSize=10.0,
            leading=12.0,
            alignment=4,
            leftIndent=16.0,
            rightIndent=16.0,
            spaceBefore=4,
            spaceAfter=4,
            textColor=colors.black,
        ),
        "CodeBlock": ParagraphStyle(
            "IEEEtranCode",
            parent=sample["Code"] if "Code" in sample else sample["Normal"],
            fontName="Courier",
            fontSize=8.5,
            leading=10.5,
            leftIndent=10.0,
            spaceBefore=3,
            spaceAfter=4,
            textColor=colors.black,
        ),
        "MathBlock": ParagraphStyle(
            "IEEEtranMath",
            parent=sample["Normal"],
            fontName=italic_font,
            fontSize=10.0,
            leading=12.0,
            alignment=1,
            spaceBefore=3,
            spaceAfter=3,
            textColor=colors.black,
        ),
        "TableCaption": ParagraphStyle(
            "IEEEtranTableCaption",
            parent=sample["Normal"],
            fontName=font_name,
            fontSize=10.0,
            leading=12.0,
            alignment=0,
            spaceBefore=6,
            spaceAfter=3,
            keepWithNext=True,
            textColor=colors.black,
        ),
        "TableCaptionCenter": ParagraphStyle(
            "IEEEtranTableCaptionCenter",
            parent=sample["Normal"],
            fontName=font_name,
            fontSize=10.0,
            leading=12.0,
            alignment=1,
            spaceBefore=6,
            spaceAfter=3,
            keepWithNext=True,
            textColor=colors.black,
        ),
        "TableCell": ParagraphStyle(
            "IEEEtranTableCell",
            parent=sample["Normal"],
            fontName=font_name,
            fontSize=9.0,
            leading=10.0,
            alignment=0,
            textColor=colors.black,
        ),
        "Caption": ParagraphStyle(
            "IEEEtranFigCaption",
            parent=sample["Normal"],
            fontName=font_name,
            fontSize=10.0,
            leading=12.0,
            alignment=0,
            spaceBefore=0,
            spaceAfter=2,
            textColor=colors.black,
        ),
        "CaptionCenter": ParagraphStyle(
            "IEEEtranFigCaptionCenter",
            parent=sample["Normal"],
            fontName=font_name,
            fontSize=10.0,
            leading=12.0,
            alignment=1,
            spaceBefore=0,
            spaceAfter=2,
            textColor=colors.black,
        ),
        "Reference": ParagraphStyle(
            "IEEEtranReference",
            parent=sample["Normal"],
            fontName=font_name,
            fontSize=9.0,
            leading=10.0,
            alignment=4,
            leftIndent=20.0,
            firstLineIndent=-20.0,
            spaceBefore=0,
            spaceAfter=0.5,
            textColor=colors.black,
        ),
        "Footnote": ParagraphStyle(
            "IEEEtranFootnote",
            parent=sample["Normal"],
            fontName=font_name,
            fontSize=8.0,
            leading=9.0,
            alignment=4,
            firstLineIndent=8.0,
            spaceBefore=0,
            spaceAfter=1.0,
            textColor=colors.black,
        ),
        "AppendixLine1": ParagraphStyle(
            "IEEEtranAppendixLine1",
            parent=sample["Normal"],
            fontName=font_name,
            fontSize=10.0,
            leading=12.0,
            alignment=1,
            spaceBefore=12,
            spaceAfter=0,
            keepWithNext=True,
            textColor=colors.black,
        ),
        "AppendixLine2": ParagraphStyle(
            "IEEEtranAppendixLine2",
            parent=sample["Normal"],
            fontName=font_name,
            fontSize=10.0,
            leading=12.0,
            alignment=1,
            spaceBefore=0,
            spaceAfter=6,
            keepWithNext=True,
            textColor=colors.black,
        ),
        "_BoldItalicFontMarker": ParagraphStyle(
            "BoldItalicRef", parent=sample["Normal"], fontName=bold_italic_font
        ),
    }


class _IEEEtranCanvas(canvas.Canvas):
    """Canvas rendering centered 10pt black page numbers matching 2607.01904v3.pdf."""

    def __init__(self, *args: Any, font_name: str = "Times-Roman", **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._page_num_font = font_name
        self._saved_page_states: list[dict[str, Any]] = []

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_page_number()
            super().showPage()
        super().save()

    def _draw_page_number(self) -> None:
        self.saveState()
        self.setFont(self._page_num_font, 10.0)
        self.setFillColor(colors.black)
        self.drawCentredString(_PAGE_W / 2.0, _PAGE_NUM_Y, str(self._pageNumber))
        self.restoreState()


def _col_index_for_frame(frame_id: str | None) -> int | None:
    if not frame_id:
        return None
    if frame_id.endswith("1"):
        return 0
    if frame_id.endswith("2"):
        return 1
    return None


class _IEEEtranDocTemplate(BaseDocTemplate):
    """Two-pass BaseDocTemplate tracking footnote positions and reserving unruled column space."""

    def __init__(
        self,
        filename: Any,
        *,
        footnotes_by_slot: dict[tuple[int, int], list[Paragraph]],
        reserved_heights: dict[tuple[int, int], float],
        recorded_refs: list[tuple[int, int, str]] | None = None,
        stamp_text: str | None = None,
        font_name: str = "Times-Roman",
        **kwargs: Any,
    ) -> None:
        super().__init__(filename, **kwargs)
        self._footnotes_by_slot = footnotes_by_slot
        self._reserved_heights = reserved_heights
        self._recorded_refs = recorded_refs
        self._stamp_text = stamp_text
        self._font_name = font_name

    def handle_frameBegin(self, resume: int = 0, pageTopFlowables: Any = None) -> None:
        f = self.frame
        if not hasattr(f, "_resbud_orig_y1"):
            f._resbud_orig_y1 = f._y1
            f._resbud_orig_h = f._height

        col_idx = _col_index_for_frame(getattr(f, "id", None))
        reserve = (
            self._reserved_heights.get((self.page, col_idx), 0.0) if col_idx is not None else 0.0
        )
        if reserve > 0.0 and f._resbud_orig_h - reserve > 40.0:
            f._y1 = f._resbud_orig_y1 + reserve
            f._height = f._resbud_orig_h - reserve
        else:
            f._y1 = f._resbud_orig_y1
            f._height = f._resbud_orig_h
        f._geom()
        super().handle_frameBegin(resume=resume, pageTopFlowables=pageTopFlowables)

    def afterFlowable(self, flowable: Any) -> None:
        if self._recorded_refs is None:
            return
        fn_ids = getattr(flowable, "_resbud_footnote_ids", None)
        if fn_ids:
            col_idx = _col_index_for_frame(getattr(self.frame, "id", None))
            if col_idx is not None:
                for fn_id in fn_ids:
                    self._recorded_refs.append((self.page, col_idx, str(fn_id)))

    def handle_pageEnd(self) -> None:
        # Draw optional Page 1 arXiv preprint stamp
        if self.page == 1 and self._stamp_text:
            self.canv.saveState()
            self.canv.setFont(self._font_name, 20.0)
            self.canv.setFillColor(colors.HexColor("#808080"))
            self.canv.translate(34.0, _PAGE_H / 2.0)
            self.canv.rotate(90)
            self.canv.drawCentredString(0, 0, self._stamp_text)
            self.canv.restoreState()

        # Draw unruled 8pt footnotes at the bottom of each column that owns footnotes
        for col_idx in (0, 1):
            paras = self._footnotes_by_slot.get((self.page, col_idx))
            if not paras:
                continue
            col_x = _COL1_X if col_idx == 0 else _COL2_X
            y_cursor = _MARGIN_BOTTOM
            # Draw from bottom-up so the final line baseline sits near _MARGIN_BOTTOM
            measured: list[tuple[Paragraph, float]] = []
            for p in paras:
                _, ph = p.wrap(_COL_W, 240.0)
                measured.append((p, ph))
            total_h = sum(ph for _, ph in measured)
            y_top = _MARGIN_BOTTOM + total_h
            y_cursor = y_top
            for p, ph in measured:
                y_cursor -= ph
                p.drawOn(self.canv, col_x, y_cursor)

        super().handle_pageEnd()


def _format_author_line_html(author_block: Any) -> str:
    parts: list[str] = []
    for item in author_block.authors:
        has_comma = item.trailing_separator.startswith(", ")
        name_html = html.escape(f"{item.name}," if has_comma else item.name)
        parts.append(name_html)
        if item.markers:
            parts.append(f'<font size="8.0"><sup>{html.escape(item.markers)}</sup></font>')
        rest = item.trailing_separator[1:] if has_comma else item.trailing_separator
        if rest:
            parts.append(html.escape(rest))
    return "".join(parts)


def _format_affiliation_line_html(author_block: Any) -> str:
    parts: list[str] = []
    for idx, aff in enumerate(author_block.affiliations):
        if idx > 0:
            parts.append("&nbsp;&nbsp;&nbsp;")
        if aff.marker:
            parts.append(f'<font size="8.0"><sup>{html.escape(aff.marker)}</sup></font>')
        parts.append(html.escape(aff.text))
    return "".join(parts)


def export_ieeetran_pdf(
    paper: PaperDraft,
    review_notes: list[dict[str, str]] | None = None,
    *,
    max_export_bytes: int = 8 * 1024 * 1024,
) -> bytes:
    """Render an ``ieeetran_research_article`` PaperDraft into a faithful US Letter PDF."""
    try:
        styles = _create_ieeetran_styles()
        font_name = styles["Body"].fontName
        author_block = build_ieeetran_author_block(
            getattr(paper, "authors", None),
            getattr(paper, "affiliations", None),
            getattr(paper, "author_info", None),
            getattr(paper, "affiliation", None),
        )
        stamp_text = format_preprint_stamp_text(getattr(paper, "preprint_overlay", None))

        # Front matter (full-width Page 1 header ONLY: Title + Authors + Affiliations)
        front_matter: list[Any] = [Paragraph(html.escape(paper.title), styles["Title"])]
        if getattr(paper, "authors", None):
            from resbud_api.services.pdf_export import _build_pdf_author_flowables

            front_matter.extend(_build_pdf_author_flowables(paper, styles, _TEXT_W))
        else:
            if author_block.authors:
                front_matter.append(
                    Paragraph(_format_author_line_html(author_block), styles["Author"])
                )
            if author_block.affiliations:
                front_matter.append(
                    Paragraph(_format_affiliation_line_html(author_block), styles["Affiliation"])
                )

        fm_h = 0.0
        for item in front_matter:
            _, h = item.wrap(_TEXT_W, _TEXT_H)
            sb = getattr(item, "getSpaceBefore", lambda: 0)()
            sa = getattr(item, "getSpaceAfter", lambda: 0)()
            fm_h += h + sb + sa
        fm_h = min(fm_h + 14.0, _TEXT_H - 180.0)
        body_col_h = _TEXT_H - fm_h - 14.0

        # Collect footnote definitions across all sections
        all_fn_defs: dict[str, str] = {}
        cleaned_sections_content: dict[str, str] = {}
        for sec in paper.sections:
            cleaned_text, defs = extract_markdown_footnotes(sec.content)
            cleaned_sections_content[sec.id] = cleaned_text
            all_fn_defs.update(defs)

        ref_section = next(
            (
                sec
                for sec in paper.sections
                if sec.id.lower() in ("references", "bibliography")
                or sec.heading.strip().lower() in ("references", "bibliography", "6. references")
            ),
            None,
        )
        body_sections = [
            sec
            for sec in paper.sections
            if sec.id.lower() not in ("references", "bibliography")
            and sec.heading.strip().lower() not in ("references", "bibliography", "6. references")
            and not is_appendix_section(sec.id, sec.heading)
        ]
        appendix_sections = [
            sec for sec in paper.sections if is_appendix_section(sec.id, sec.heading)
        ]

        figure_lookup: dict[str, Any] = {}
        if paper.figures:
            for fig in paper.figures:
                figure_lookup[fig.id] = fig
                fig_canonical_id = getattr(fig, "figure_id", None)
                if isinstance(fig_canonical_id, str) and fig_canonical_id:
                    figure_lookup[fig_canonical_id] = fig
                figure_lookup[fig.filename] = fig

        def _build_story_and_templates() -> tuple[list[Any], list[PageTemplate]]:
            span_templates: list[PageTemplate] = []
            span_counter = [0]

            frame_top = Frame(
                _COL1_X,
                _PAGE_H - _MARGIN_TOP - fm_h,
                _TEXT_W,
                fm_h,
                id="F_top",
                leftPadding=0,
                rightPadding=0,
                topPadding=0,
                bottomPadding=0,
            )
            frame_b1 = Frame(
                _COL1_X,
                _MARGIN_BOTTOM,
                _COL_W,
                body_col_h,
                id="F_b1",
                leftPadding=0,
                rightPadding=0,
                topPadding=0,
                bottomPadding=0,
            )
            frame_b2 = Frame(
                _COL2_X,
                _MARGIN_BOTTOM,
                _COL_W,
                body_col_h,
                id="F_b2",
                leftPadding=0,
                rightPadding=0,
                topPadding=0,
                bottomPadding=0,
            )
            frame_c1 = Frame(
                _COL1_X,
                _MARGIN_BOTTOM,
                _COL_W,
                _TEXT_H,
                id="F_c1",
                leftPadding=0,
                rightPadding=0,
                topPadding=0,
                bottomPadding=0,
            )
            frame_c2 = Frame(
                _COL2_X,
                _MARGIN_BOTTOM,
                _COL_W,
                _TEXT_H,
                id="F_c2",
                leftPadding=0,
                rightPadding=0,
                topPadding=0,
                bottomPadding=0,
            )

            first_page_tpl = PageTemplate(id="FirstPage", frames=[frame_top, frame_b1, frame_b2])
            later_pages_tpl = PageTemplate(id="LaterPages", frames=[frame_c1, frame_c2])

            story: list[Any] = []
            story.extend(front_matter)
            story.append(FrameBreak())
            story.append(NextPageTemplate("LaterPages"))

            # Column 1 starts with Abstract (9pt bold, bold-italic Abstract—)
            if paper.abstract.strip():
                story.append(
                    Paragraph(
                        f"<i>Abstract</i>—{html.escape(paper.abstract.strip())}",
                        styles["AbstractBody"],
                    )
                )
            if getattr(paper, "include_index_terms", None) is True and paper.keywords:
                story.append(
                    Paragraph(
                        f"<i>Index Terms</i>—{html.escape(', '.join(paper.keywords))}",
                        styles["Keywords"],
                    )
                )

            def _measure_flowables_height(items: list[Any]) -> float:
                total = 0.0
                for fl in items:
                    if hasattr(fl, "_content") and isinstance(fl._content, list):
                        total += _measure_flowables_height(fl._content)
                    else:
                        _, fh = fl.wrap(_TEXT_W, _TEXT_H)
                        sb = getattr(fl, "getSpaceBefore", lambda: 0)()
                        sa = getattr(fl, "getSpaceAfter", lambda: 0)()
                        total += fh + sb + sa
                return total

            def _emit_full_width_span(span_flowables: list[Any]) -> None:
                span_counter[0] += 1
                tpl_id = f"SpanTop_{span_counter[0]}"
                span_h = _measure_flowables_height(span_flowables)
                span_h = min(span_h + 12.0, _TEXT_H - 120.0)
                rem_h = _TEXT_H - span_h - 10.0

                f_span = Frame(
                    _COL1_X,
                    _PAGE_H - _MARGIN_TOP - span_h,
                    _TEXT_W,
                    span_h,
                    id=f"F_span_{span_counter[0]}",
                    leftPadding=0,
                    rightPadding=0,
                    topPadding=0,
                    bottomPadding=0,
                )
                f_sb1 = Frame(
                    _COL1_X,
                    _MARGIN_BOTTOM,
                    _COL_W,
                    rem_h,
                    id=f"F_sb1_{span_counter[0]}",
                    leftPadding=0,
                    rightPadding=0,
                    topPadding=0,
                    bottomPadding=0,
                )
                f_sb2 = Frame(
                    _COL2_X,
                    _MARGIN_BOTTOM,
                    _COL_W,
                    rem_h,
                    id=f"F_sb2_{span_counter[0]}",
                    leftPadding=0,
                    rightPadding=0,
                    topPadding=0,
                    bottomPadding=0,
                )
                span_templates.append(PageTemplate(id=tpl_id, frames=[f_span, f_sb1, f_sb2]))

                story.append(NextPageTemplate(tpl_id))
                story.append(PageBreak())
                story.extend(span_flowables)
                story.append(NextPageTemplate("LaterPages"))
                story.append(FrameBreak())

            def _full_width_figure(img_src: str, caption_text: str) -> None:
                span_story: list[Any] = []
                _render_figure_src_to_pdf(
                    span_story,
                    img_src,
                    caption_text,
                    styles,
                    max_width=_TEXT_W,
                    figure_lookup=figure_lookup,
                    ieeetran_caption=True,
                    math_fontset="cm",
                )
                _emit_full_width_span(span_story)

            def _full_width_table(headers: list[str], rows: list[list[str]]) -> None:
                span_story: list[Any] = []
                _render_table_to_pdf(
                    span_story,
                    headers,
                    rows,
                    styles,
                    max_width=_TEXT_W,
                    booktabs=True,
                    math_fontset="cm",
                )
                _emit_full_width_span(span_story)

            eq_counter = 1
            fig_counter = [0]
            tbl_counter = [0]

            for sec_idx, section in enumerate(body_sections, start=1):
                clean_title = clean_heading_text(section.heading)
                heading_text = format_ieeetran_heading_1(sec_idx, clean_title)
                h1_style = (
                    ParagraphStyle(
                        "IEEEtranH1First",
                        parent=styles["Heading1"],
                        spaceBefore=6,
                    )
                    if sec_idx == 1
                    else styles["Heading1"]
                )
                story.append(Paragraph(_to_small_caps_html(heading_text), h1_style))
                blocks = parse_markdown_blocks(
                    cleaned_sections_content.get(section.id, section.content)
                )
                eq_counter = render_blocks_to_pdf(
                    story,
                    blocks,
                    styles,
                    section_index=sec_idx,
                    numbered=True,
                    max_width=_COL_W,
                    two_column=True,
                    figure_lookup=figure_lookup,
                    equation_counter=eq_counter,
                    template_id=IEEETRAN_TEMPLATE_ID,
                    figure_counter=fig_counter,
                    table_counter=tbl_counter,
                    full_width_figure_handler=_full_width_figure,
                    full_width_table_handler=_full_width_table,
                )

            # Publication Statements
            pub_stmts = getattr(paper, "publication_statements", None)
            if pub_stmts is not None:
                stmt_pairs = [
                    ("Data Availability.", getattr(pub_stmts, "data_availability", None)),
                    ("Supplementary Material.", getattr(pub_stmts, "supplementary_material", None)),
                    ("Funding.", getattr(pub_stmts, "funding", None)),
                    ("Conflict of Interest.", getattr(pub_stmts, "conflict_of_interest", None)),
                    ("Acknowledgments.", getattr(pub_stmts, "acknowledgments", None)),
                ]
                for label, value in stmt_pairs:
                    if value and value.strip():
                        story.append(
                            Paragraph(
                                f"<b>{html.escape(label)}</b> {html.escape(value.strip())}",
                                styles["Body"],
                            )
                        )

            # References
            if paper.references:
                story.append(Paragraph(_to_small_caps_html("REFERENCES"), styles["Heading1"]))
                for ref_idx, ref in enumerate(paper.references, start=1):
                    ref_num = ref.citation_number or ref_idx
                    segments = format_ieee_reference_segments(ref, ref_num)
                    ref_html = "".join(
                        f"<i>{html.escape(txt)}</i>" if is_it else html.escape(txt)
                        for txt, is_it in segments
                    )
                    story.append(Paragraph(ref_html, styles["Reference"]))
            elif ref_section:
                story.append(Paragraph(_to_small_caps_html("REFERENCES"), styles["Heading1"]))
                blocks = parse_markdown_blocks(
                    cleaned_sections_content.get(ref_section.id, ref_section.content)
                )
                render_blocks_to_pdf(
                    story,
                    blocks,
                    styles,
                    section_index=len(body_sections) + 1,
                    numbered=False,
                    max_width=_COL_W,
                    two_column=True,
                    template_id=IEEETRAN_TEMPLATE_ID,
                )

            # Appendices
            for app_idx, app_sec in enumerate(appendix_sections, start=1):
                label_line, title_line = format_ieeetran_appendix_heading(app_idx, app_sec.heading)
                story.append(Paragraph(_to_small_caps_html(label_line), styles["AppendixLine1"]))
                story.append(Paragraph(_to_small_caps_html(title_line), styles["AppendixLine2"]))
                app_blocks = parse_markdown_blocks(
                    cleaned_sections_content.get(app_sec.id, app_sec.content)
                )
                eq_counter = render_blocks_to_pdf(
                    story,
                    app_blocks,
                    styles,
                    section_index=len(body_sections) + app_idx,
                    numbered=True,
                    max_width=_COL_W,
                    two_column=True,
                    figure_lookup=figure_lookup,
                    equation_counter=eq_counter,
                    template_id=IEEETRAN_TEMPLATE_ID,
                    figure_counter=fig_counter,
                    table_counter=tbl_counter,
                    full_width_figure_handler=_full_width_figure,
                    full_width_table_handler=_full_width_table,
                )

            if review_notes:
                story.append(Spacer(1, 6))
                story.append(
                    Paragraph(_to_small_caps_html("AUTHOR REVIEW NOTES"), styles["Heading1"])
                )
                for n_idx, note in enumerate(review_notes, start=1):
                    sec_name = html.escape(note["section"])
                    msg_text = html.escape(note["message"])
                    story.append(
                        Paragraph(f"<b>{n_idx}. [{sec_name}]</b> {msg_text}", styles["ListItem"])
                    )

            return story, [first_page_tpl, later_pages_tpl, *span_templates]

        # Pass 1: discover exact (page, col_idx) coordinates for footnotes
        recorded_refs: list[tuple[int, int, str]] = []
        story_p1, tpls_p1 = _build_story_and_templates()
        pass1_buf = io.BytesIO()
        doc_p1 = _IEEEtranDocTemplate(
            pass1_buf,
            footnotes_by_slot={},
            reserved_heights={},
            recorded_refs=recorded_refs,
            stamp_text=stamp_text,
            font_name=font_name,
            pagesize=letter,
            leftMargin=_MARGIN_LR,
            rightMargin=_MARGIN_LR,
            topMargin=_MARGIN_TOP,
            bottomMargin=_MARGIN_BOTTOM,
        )
        doc_p1.addPageTemplates(tpls_p1)
        doc_p1.build(
            story_p1, canvasmaker=lambda *a, **kw: _IEEEtranCanvas(*a, font_name=font_name, **kw)
        )

        # Assemble footnotes per (page, col_idx)
        footnotes_by_slot: dict[tuple[int, int], list[Paragraph]] = {}
        if author_block.footnotes:
            footnotes_by_slot[(1, 0)] = [
                Paragraph(html.escape(note), styles["Footnote"]) for note in author_block.footnotes
            ]

        seen_fn_ids: set[str] = set()
        for page_num, col_idx, fn_id in recorded_refs:
            if fn_id in seen_fn_ids or fn_id not in all_fn_defs:
                continue
            seen_fn_ids.add(fn_id)
            fn_html = (
                f'<font size="6.0"><sup>{html.escape(fn_id)}</sup></font>'
                f"{html.escape(all_fn_defs[fn_id])}"
            )
            footnotes_by_slot.setdefault((page_num, col_idx), []).append(
                Paragraph(fn_html, styles["Footnote"])
            )

        reserved_heights: dict[tuple[int, int], float] = {}
        for slot, paras in footnotes_by_slot.items():
            total_fn_h = 0.0
            for p in paras:
                _, ph = p.wrap(_COL_W, 240.0)
                total_fn_h += ph
            reserved_heights[slot] = total_fn_h + 12.0  # 12pt clean whitespace gap, no rule

        # Pass 2: final render with exact reserved footnote slots (only rebuild if footnotes exist)
        if not footnotes_by_slot:
            result = pass1_buf.getvalue()
        else:
            story_p2, tpls_p2 = _build_story_and_templates()
            pass2_buf = io.BytesIO()
            doc_p2 = _IEEEtranDocTemplate(
                pass2_buf,
                footnotes_by_slot=footnotes_by_slot,
                reserved_heights=reserved_heights,
                recorded_refs=None,
                stamp_text=stamp_text,
                font_name=font_name,
                pagesize=letter,
                leftMargin=_MARGIN_LR,
                rightMargin=_MARGIN_LR,
                topMargin=_MARGIN_TOP,
                bottomMargin=_MARGIN_BOTTOM,
            )
            doc_p2.addPageTemplates(tpls_p2)
            doc_p2.build(
                story_p2,
                canvasmaker=lambda *a, **kw: _IEEEtranCanvas(*a, font_name=font_name, **kw),
            )
            result = pass2_buf.getvalue()
    except Exception as exc:
        raise ResbudError(500) from exc

    if len(result) > max_export_bytes:
        raise ResbudError(413)

    return result
