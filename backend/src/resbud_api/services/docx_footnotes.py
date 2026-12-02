"""OpenXML footnote, small-caps, and optional preprint margin stamp helpers for DOCX export."""

from __future__ import annotations

import html
import re
from typing import Any

from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn

_FOOTNOTES_REL_TYPE = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes"
)
_FOOTNOTES_CONTENT_TYPE = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"
)

_ROMAN_NUMERAL_RE = re.compile(r"^[IVXLCDM]+\.?$")


def to_small_caps_source(text: str) -> str:
    """Format heading text so OpenXML ``w:smallCaps`` renders genuine 10pt/8pt small caps.

    In Word/LibreOffice, ``w:smallCaps`` shrinks lowercase characters to ~80% cap height
    while keeping uppercase characters at 100%. Words in ALL CAPS would otherwise lose
    the small-caps contrast. Roman numerals and short acronyms remain uppercase.
    """
    tokens = text.split()
    out: list[str] = []
    for idx, tok in enumerate(tokens):
        if _ROMAN_NUMERAL_RE.match(tok):
            out.append(tok)
        elif idx == 1 and len(tok) == 1 and tok.isalpha():
            # e.g. "APPENDIX A" -> keep "A" uppercase
            out.append(tok.upper())
        elif "-" in tok:
            parts = tok.split("-")
            out.append("-".join(p.capitalize() if len(p) > 1 else p.upper() for p in parts))
        elif (
            len(tok) <= 3
            and tok.isupper()
            and tok.isalpha()
            and tok.lower()
            not in (
                "and",
                "the",
                "for",
                "are",
                "but",
                "not",
                "you",
                "all",
                "can",
                "has",
                "was",
                "one",
                "our",
                "out",
                "use",
                "why",
                "how",
            )
        ):
            out.append(tok)
        else:
            out.append(tok.capitalize())
    return " ".join(out)


class DocxFootnoteManager:
    """Builds native Word OpenXML ``word/footnotes.xml`` with unruled 8 pt footnotes."""

    def __init__(self, document: Any, font_name: str = "Times New Roman") -> None:
        self.document = document
        self.font_name = font_name
        self._next_id = 1
        self._entries: list[tuple[int, str, bool]] = []

    def add_footnote_ref(
        self, paragraph: Any, text: str, *, unnumbered: bool = False
    ) -> int | None:
        """Append a footnote reference to ``paragraph`` and queue its OpenXML definition."""
        clean_text = text.strip()
        if not clean_text:
            return None
        fn_id = self._next_id
        self._next_id += 1
        self._entries.append((fn_id, clean_text, unnumbered))

        run = paragraph.add_run()
        r_elem = run._r
        r_pr = OxmlElement("w:rPr")
        r_fonts = OxmlElement("w:rFonts")
        r_fonts.set(qn("w:ascii"), self.font_name)
        r_fonts.set(qn("w:hAnsi"), self.font_name)
        r_fonts.set(qn("w:cs"), self.font_name)
        r_pr.append(r_fonts)
        vert = OxmlElement("w:vertAlign")
        vert.set(qn("w:val"), "superscript")
        r_pr.append(vert)
        sz = OxmlElement("w:sz")
        sz.set(qn("w:val"), "12")
        r_pr.append(sz)
        r_elem.append(r_pr)

        ref_elem = OxmlElement("w:footnoteReference")
        ref_elem.set(qn("w:id"), str(fn_id))
        if unnumbered:
            ref_elem.set(qn("w:customMarkFollows"), "1")
        r_elem.append(ref_elem)
        return fn_id

    def finalize(self) -> None:
        """Write ``word/footnotes.xml`` into the DOCX package if any footnotes exist."""
        if not self._entries:
            return

        # Empty separator & continuationSeparator suppress the horizontal rule (IEEEtran style)
        parts = [
            f"<w:footnotes {nsdecls('w')}>",
            '<w:footnote w:type="separator" w:id="-1">'
            '<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="60" w:lineRule="auto"/></w:pPr>'
            "<w:r/></w:p></w:footnote>",
            '<w:footnote w:type="continuationSeparator" w:id="0">'
            '<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="60" w:lineRule="auto"/></w:pPr>'
            "<w:r/></w:p></w:footnote>",
        ]

        escaped_font = html.escape(self.font_name)
        r_fonts_xml = (
            f'<w:rFonts w:ascii="{escaped_font}" w:hAnsi="{escaped_font}" '
            f'w:cs="{escaped_font}" w:eastAsia="{escaped_font}"/>'
        )
        for fn_id, fn_text, unnumbered in self._entries:
            escaped_text = html.escape(fn_text)
            if unnumbered:
                marker_xml = ""
            else:
                marker_xml = (
                    f"<w:r><w:rPr>{r_fonts_xml}"
                    '<w:vertAlign w:val="superscript"/><w:sz w:val="12"/><w:szCs w:val="12"/>'
                    f"</w:rPr><w:footnoteRef/></w:r>"
                )
            parts.append(
                f'<w:footnote w:id="{fn_id}">'
                "<w:p>"
                '<w:pPr><w:ind w:firstLine="160"/>'
                '<w:spacing w:before="0" w:after="20" w:line="180" w:lineRule="exact"/></w:pPr>'
                f"{marker_xml}"
                f"<w:r><w:rPr>{r_fonts_xml}"
                '<w:color w:val="000000"/><w:sz w:val="16"/><w:szCs w:val="16"/>'
                f'</w:rPr><w:t xml:space="preserve">{escaped_text}</w:t></w:r>'
                "</w:p>"
                "</w:footnote>"
            )
        parts.append("</w:footnotes>")
        xml_bytes = "".join(parts).encode("utf-8")

        part = Part(
            PackURI("/word/footnotes.xml"),
            _FOOTNOTES_CONTENT_TYPE,
            xml_bytes,
            self.document.part.package,
        )
        self.document.part.relate_to(part, _FOOTNOTES_REL_TYPE)


def format_preprint_stamp_text(overlay: Any) -> str | None:
    """Format the arXiv stamp string only from supplied metadata; never fabricates values."""
    if overlay is None or not getattr(overlay, "enabled", False):
        return None
    arxiv_id = (getattr(overlay, "arxiv_id", None) or "").strip()
    if not arxiv_id:
        return None
    version = (getattr(overlay, "version", None) or "").strip()
    subject = (getattr(overlay, "subject_classification", None) or "").strip()
    date_str = (getattr(overlay, "submission_date", None) or "").strip()

    id_part = arxiv_id
    if not id_part.lower().startswith("arxiv:"):
        id_part = f"arXiv:{id_part}"
    if version and not id_part.endswith(version):
        id_part = f"{id_part}{version}"

    pieces = [id_part]
    if subject:
        subj_clean = subject.strip("[]")
        pieces.append(f"[{subj_clean}]")
    if date_str:
        pieces.append(date_str)
    return "  ".join(pieces)


def add_arxiv_preprint_stamp_to_docx(section: Any, overlay: Any) -> None:
    """Add an optional vertical rotated arXiv preprint stamp in the left margin of Page 1."""
    stamp_text = format_preprint_stamp_text(overlay)
    if not stamp_text:
        return
    try:
        section.different_first_page_header_footer = True
        header = section.first_page_header
        p = header.paragraphs[0] if header.paragraphs else header.add_paragraph()
        p.paragraph_format.space_before = 0
        p.paragraph_format.space_after = 0
        run = p.add_run()
        escaped = html.escape(stamp_text)
        # VML vertical rotated text box anchored at left margin of page 1
        pict_xml = (
            f"<w:pict {nsdecls('w', 'v', 'o')}>"
            '<v:shape id="ArxivPreprintStamp" type="#_x0000_t202" '
            'style="position:absolute;margin-left:14pt;margin-top:200pt;'
            "width:30pt;height:400pt;z-index:251658240;mso-position-horizontal-relative:page;"
            'mso-position-vertical-relative:page;mso-wrap-style:none" '
            'filled="f" stroked="f">'
            '<v:textbox style="mso-layout-flow-alt:bottom-to-top;mso-fit-shape-to-text:t" inset="0,0,0,0">'
            "<w:txbxContent><w:p><w:r><w:rPr>"
            '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/>'
            '<w:color w:val="808080"/><w:sz w:val="40"/><w:szCs w:val="40"/>'
            f"</w:rPr><w:t>{escaped}</w:t></w:r></w:p></w:txbxContent>"
            "</v:textbox>"
            "</v:shape>"
            "</w:pict>"
        )
        run._r.append(parse_xml(pict_xml))
    except Exception:
        # Optional stamp must never break DOCX export
        pass
