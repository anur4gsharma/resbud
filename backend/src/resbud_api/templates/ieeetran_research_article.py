"""IEEEtran Two-Column Research Paper template configuration and formatting rules.

Modelled faithfully on the reference arXiv/IEEEtran document (`2607.01904v3.pdf`):
US Letter (612 x 792 pt), symmetric 49 pt (0.68 in) side margins, 12 pt (0.166 in) gutter,
251 pt (3.487 in) equal columns, regular-weight 24 pt title, inline centered authors with
symbolic superscripts (*, †, ‡), Column-1 bold 9 pt Abstract without mandatory Index Terms,
regular-weight small-caps Roman H1 headings, italic alphabetical H2 headings, 2em-indented
italic run-in lowercase H3 headings (a) ...:), unruled 8 pt footnotes, booktabs statistical
tables, and centered small-caps Appendix headings.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from resbud_api.templates.base import (
    DocumentTemplateConfig,
    HeadingStyleConfig,
    MarginsConfig,
    TypographyConfig,
)
from resbud_api.templates.ieee_conference import (
    UNNUMBERED_IEEE_SECTIONS,
    int_to_letter,
    int_to_roman,
)

IEEETRAN_TEMPLATE_ID = "ieeetran_research_article"

# Standard symbolic markers matching 2607.01904v3.pdf (*, †, ‡, §, ¶, ‖, ...)
AUTHOR_SYMBOL_MARKERS: tuple[str, ...] = (
    "*",
    "†",
    "‡",
    "§",
    "¶",
    "‖",
    "**",
    "††",
    "‡‡",
    "§§",
)

IEEETRAN_RESEARCH_TYPOGRAPHY = TypographyConfig(
    font_family="Times New Roman",
    title_size_pt=24.0,
    subtitle_size_pt=12.0,
    author_name_size_pt=11.0,
    author_detail_size_pt=10.0,
    abstract_heading_size_pt=9.0,
    abstract_body_size_pt=9.0,
    heading_1_size_pt=10.0,
    heading_2_size_pt=10.0,
    heading_3_size_pt=10.0,
    body_size_pt=10.0,
    caption_size_pt=10.0,
    table_cell_size_pt=9.0,
    reference_size_pt=9.0,
)

IEEETRAN_RESEARCH_ARTICLE_CONFIG = DocumentTemplateConfig(
    template_id=IEEETRAN_TEMPLATE_ID,
    display_name="IEEEtran Two-Column Research Paper",
    category="Academic Research",
    default_page_layout="two_column_academic",
    default_typography=IEEETRAN_RESEARCH_TYPOGRAPHY,
    default_equation_format="omml",
    default_citation_format="ieee",
    default_reference_format="IEEE bibliography",
    page_width_inch=8.5,
    page_height_inch=11.0,
    # Measured from 2607.01904v3.pdf: 48.96 bp (~0.68 in) L/R, ~52 bp (0.72 in) top, ~54 bp (0.75 in) bottom
    margins=MarginsConfig(top=0.72, bottom=0.75, left=0.68, right=0.68),
    column_count=2,
    # Measured gutter: 11.96 bp (12 pt TeX = 0.166 in = 240 twips)
    column_gap_inch=0.166,
    column_spacing_twips=240,
    heading_styles=HeadingStyleConfig(
        level_1_case="upper",
        level_1_alignment="center",
        level_1_small_caps=True,
        level_1_bold=False,
        level_1_numbering="roman",
        level_2_case="title",
        level_2_alignment="left",
        level_2_italic=True,
        level_2_bold=False,
        level_2_numbering="letter",
        level_3_case="preserve",
        level_3_alignment="left",
        level_3_italic=True,
        level_3_bold=False,
        level_3_numbering="lowercase_paren",
    ),
    line_spacing=1.20,
    space_after_body_pt=0.0,
    abstract_prefix="Abstract—",
    index_terms_prefix="Index Terms—",
    references_heading="References",
    acknowledgment_heading="Acknowledgments",
)


def int_to_lower_letter(n: int) -> str:
    """Convert 1-based index to lowercase Latin letter sequence (1 -> 'a', 26 -> 'z', 27 -> 'aa')."""
    return int_to_letter(n).lower()


def is_appendix_section(section_id: str, heading: str) -> bool:
    """Return True when a section represents an appendix rather than a primary body section."""
    sid = section_id.strip().lower()
    hd = heading.strip().lower()
    return sid == "appendix" or sid.startswith("appendix_") or bool(re.match(r"^appendix\b", hd))


def format_ieeetran_heading_1(num: int, heading_text: str) -> str:
    """Format a primary section heading for IEEEtran research articles (e.g. 'I. INTRODUCTION')."""
    clean_text = heading_text.strip()
    match = re.match(r"^(?:[IVXLCDM]+|\d+)(?:\.|\s)\s*(.+)$", clean_text, re.IGNORECASE)
    if match:
        clean_text = match.group(1).strip()

    lowered = clean_text.lower()
    if lowered in ("reference", "references"):
        return "REFERENCES"
    if lowered in ("acknowledgment", "acknowledgments", "acknowledgements"):
        return clean_text.upper()
    if lowered in UNNUMBERED_IEEE_SECTIONS:
        return clean_text.upper()

    return f"{int_to_roman(num)}. {clean_text.upper()}"


def format_ieeetran_heading_2(letter_idx: int, subheading_text: str) -> str:
    """Format a level-2 subheading (e.g. 'A. Empirical Evidence on AI Coding Tools')."""
    clean_text = subheading_text.strip()
    match = re.match(r"^[A-Z](?:\.|\s)\s*(.+)$", clean_text)
    if match:
        clean_text = match.group(1).strip()
    return f"{int_to_letter(letter_idx)}. {clean_text}"


def format_ieeetran_heading_3(letter_idx: int, subsubheading_text: str) -> str:
    """Format a level-3 run-in subheading (e.g. 'a) Pull-request and review history:')."""
    clean_text = subsubheading_text.strip()
    match = re.match(r"^(?:[a-z]+|\d+)(?:\)|\.|\s)\s*(.+)$", clean_text, re.IGNORECASE)
    if match:
        clean_text = match.group(1).strip()
    clean_text = clean_text.rstrip(":")
    return f"{int_to_lower_letter(letter_idx)}) {clean_text}:"


def format_ieeetran_appendix_heading(appendix_idx: int, heading_text: str) -> tuple[str, str]:
    """Return (label_line, title_line) for centered small-caps Appendix headings.

    Examples:
    - 1, 'Appendix A: Dataset Summary' -> ('APPENDIX A', 'DATASET SUMMARY')
    - 2, 'Automated-Account Detection' -> ('APPENDIX B', 'AUTOMATED-ACCOUNT DETECTION')
    """
    clean = heading_text.strip()
    clean = re.sub(r"^appendix(?:\s+[A-Z0-9]+)?\s*[:.\-–—]?\s*", "", clean, flags=re.IGNORECASE)
    label = f"APPENDIX {int_to_letter(appendix_idx)}"
    title = clean.upper() if clean else f"SUPPLEMENTARY SECTION {int_to_letter(appendix_idx)}"
    return label, title


def format_ieeetran_table_caption(table_num: int, caption_text: str) -> tuple[str, str]:
    """Return (prefix, title) for IEEEtran table caption ('TABLE I:', 'Title')."""
    clean = re.sub(
        r"^(?:TABLE|Table)\s+[IVXLCDM0-9]+\s*[:.\-–—]?\s*",
        "",
        caption_text.strip(),
    )
    return f"TABLE {int_to_roman(table_num)}:", clean


def format_ieeetran_figure_caption(fig_num: int, caption_text: str) -> str:
    """Return 'Fig. N: Caption text.' matching 2607.01904v3.pdf."""
    clean = re.sub(
        r"^(?:Figure|Fig\.?)\s*\d+\s*[:.\-–—]?\s*",
        "",
        caption_text.strip(),
        flags=re.IGNORECASE,
    )
    return f"Fig. {fig_num}: {clean}"


@dataclass(frozen=True)
class FormattedAuthorRun:
    """One author entry for the centered inline author list."""

    name: str
    markers: str
    trailing_separator: str


@dataclass(frozen=True)
class FormattedAffiliationItem:
    """One symbolic affiliation entry for the grouped affiliation line."""

    marker: str
    text: str


@dataclass(frozen=True)
class IEEEtranAuthorBlock:
    """Structured author/affiliation/footnote layout without invented metadata."""

    authors: list[FormattedAuthorRun]
    affiliations: list[FormattedAffiliationItem]
    footnotes: list[str]


def _marker_for_index(idx: int) -> str:
    if idx < len(AUTHOR_SYMBOL_MARKERS):
        return AUTHOR_SYMBOL_MARKERS[idx]
    return f"*{idx + 1}"


def _format_affiliation_text(aff: Any) -> str:
    if isinstance(aff, str):
        return aff.strip()
    parts: list[str] = []
    dept = (getattr(aff, "department", None) or "").strip()
    inst = (getattr(aff, "institution", None) or "").strip()
    city = (getattr(aff, "city", None) or "").strip()
    state = (getattr(aff, "state", None) or "").strip()
    country = (getattr(aff, "country", None) or "").strip()
    if dept:
        parts.append(dept)
    if inst:
        parts.append(inst)
    loc = ", ".join(p for p in (city, state, country) if p)
    if loc:
        parts.append(loc)
    return ", ".join(parts)


def build_ieeetran_author_block(
    authors: list[Any] | None,
    affiliations: list[Any] | None,
    author_info: str | None = None,
    affiliation_str: str | None = None,
) -> IEEEtranAuthorBlock:
    """Build inline symbolic author list, grouped affiliation line, and supplied author footnotes.

    Strictly uses only supplied user metadata; never fabricates affiliations, titles, emails, or ORCIDs.
    """
    if not authors:
        fallback_authors: list[FormattedAuthorRun] = []
        if author_info and author_info.strip():
            fallback_authors.append(
                FormattedAuthorRun(name=author_info.strip(), markers="", trailing_separator="")
            )
        fallback_affs: list[FormattedAffiliationItem] = []
        if affiliation_str and affiliation_str.strip():
            fallback_affs.append(FormattedAffiliationItem(marker="", text=affiliation_str.strip()))
        return IEEEtranAuthorBlock(
            authors=fallback_authors, affiliations=fallback_affs, footnotes=[]
        )

    sorted_authors = sorted(authors, key=lambda a: getattr(a, "order", 1))
    aff_by_id = {
        getattr(aff, "id", ""): aff for aff in (affiliations or []) if getattr(aff, "id", "")
    }

    # Assign markers in order of first affiliation appearance across sorted authors
    marker_by_aff_id: dict[str, str] = {}
    ordered_affs: list[FormattedAffiliationItem] = []

    for author in sorted_authors:
        for aid in getattr(author, "affiliation_ids", None) or []:
            if aid in aff_by_id and aid not in marker_by_aff_id:
                aff_text = _format_affiliation_text(aff_by_id[aid])
                if aff_text:
                    marker = _marker_for_index(len(ordered_affs))
                    marker_by_aff_id[aid] = marker
                    ordered_affs.append(FormattedAffiliationItem(marker=marker, text=aff_text))

    # Include any remaining affiliations not explicitly linked to an author
    for aff in affiliations or []:
        aid = getattr(aff, "id", "")
        if aid and aid not in marker_by_aff_id:
            aff_text = _format_affiliation_text(aff)
            if aff_text:
                marker = _marker_for_index(len(ordered_affs))
                marker_by_aff_id[aid] = marker
                ordered_affs.append(FormattedAffiliationItem(marker=marker, text=aff_text))

    n_authors = len(sorted_authors)
    author_runs: list[FormattedAuthorRun] = []
    footnotes: list[str] = []
    seen_footnotes: set[str] = set()

    for idx, author in enumerate(sorted_authors):
        name = (getattr(author, "name", "") or "").strip()
        if not name:
            continue
        aff_ids = getattr(author, "affiliation_ids", None) or []
        markers_list = [marker_by_aff_id[aid] for aid in aff_ids if aid in marker_by_aff_id]
        # If there is exactly one affiliation and author did not specify affiliation_ids, link it implicitly
        if not markers_list and len(ordered_affs) == 1 and not aff_ids:
            markers_list = [ordered_affs[0].marker]
        markers_str = ",".join(markers_list)

        if n_authors == 1:
            sep = ""
        elif idx == n_authors - 1:
            sep = ""
        elif n_authors == 2 and idx == 0:
            sep = " and "
        elif idx == n_authors - 2:
            sep = ", and "
        else:
            sep = ", "

        # For 2+ authors with commas, comma precedes superscript marker (e.g. "Hao He,*")
        # matching 2607.01904v3.pdf
        author_runs.append(
            FormattedAuthorRun(name=name, markers=markers_str, trailing_separator=sep)
        )

        # Author footnotes: only from explicitly supplied metadata
        note = (getattr(author, "author_footnote", None) or "").strip()
        if note and note not in seen_footnotes:
            footnotes.append(note)
            seen_footnotes.add(note)
        funding = (getattr(author, "funding_acknowledgment", None) or "").strip()
        if funding and funding not in seen_footnotes:
            footnotes.append(funding)
            seen_footnotes.add(funding)
        if getattr(author, "is_corresponding", False):
            email = (getattr(author, "email", None) or "").strip()
            if email:
                corr_note = f"Corresponding author: {name} ({email})."
                if corr_note not in seen_footnotes:
                    footnotes.append(corr_note)
                    seen_footnotes.add(corr_note)

    return IEEEtranAuthorBlock(
        authors=author_runs,
        affiliations=ordered_affs,
        footnotes=footnotes,
    )
