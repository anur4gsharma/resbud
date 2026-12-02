"""Centralized final-manuscript validation gate.

Every manuscript that is marked complete, exported, or reported as publication-ready must pass
this deterministic validator. Findings are classified as ``blocking``, ``warning``, or ``info``.
A manuscript with any blocking finding is never publication-ready.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal

from resbud_api.domain.models import (
    PaperDraft,
    PaperSection,
    ReferenceInput,
    ReviewWarning,
    WarningCode,
)
from resbud_api.providers.base import ResearchBrief
from resbud_api.services.manuscript_sanitizer import (
    LeakMatch,
    has_blocking_leakage,
    scan_text_for_leakage,
)
from resbud_api.services.provenance import (
    assess_provenance,
    provenance_disclosure_coverage,
)

FindingSeverity = Literal["blocking", "warning", "info"]

FIGURE_MARKER_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
FIGURE_REFERENCE_RE = re.compile(r"\b(?:Fig\.?|Figure)\s*(\d+)\b", re.IGNORECASE)
TABLE_REFERENCE_RE = re.compile(r"\bTable\s+(\d+)\b", re.IGNORECASE)
SECTION_REFERENCE_RE = re.compile(r"\bSection\s+(\d+)\b", re.IGNORECASE)
CITATION_GROUP_RE = re.compile(r"\[(\d+(?:\s*[-–—,]\s*\d+)*)\]")
EQ_REFERENCE_RE = re.compile(r"\b(?:Eq\.?|Equation)\s*\((\d+)\)", re.IGNORECASE)
DISPLAY_MATH_RE = re.compile(
    r"\$\$(?P<dollar>[\s\S]*?)\$\$"
    r"|\\\[(?P<bracket>[\s\S]*?)\\\]"
    r"|\\begin\{(?P<env>equation|align|aligned|gather|multline|matrix|pmatrix|bmatrix|vmatrix|cases)\*?\}"
    r"(?P<envbody>[\s\S]*?)"
    r"\\end\{(?P=env)\*?\}",
    re.IGNORECASE,
)
INLINE_MATH_RE = re.compile(r"(?<!\$)\$(?!\$)([^$\n]+?)(?<!\$)\$(?!\$)")
AUTHOR_PLACEHOLDER_RE = re.compile(
    r"\b(?:author\s+name|first\s+last|john\s+doe|jane\s+doe|your\s+name|tbd|unknown\s+author|"
    r"insert\s+author|affiliation\s+placeholder)\b",
    re.IGNORECASE,
)
RAW_JSON_RE = re.compile(
    r'^\s*\{[\s\S]*"(?:schema_version|sections|review_warnings|content)"\s*:',
    re.MULTILINE,
)
HTML_RESIDUE_RE = re.compile(
    r"</?(?:br|p|div|span|html|body|table|tr|td|b|i|em|strong)\b[^>]*>", re.I
)
CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
LONG_TOKEN_RE = re.compile(r"\S{160,}")
LITERAL_NEWLINE_RE = re.compile(r"\\n")
UNBALANCED_ENV_RE = re.compile(r"\\(begin|end)\{([^{}]+)\}")
REFERENCE_LINE_RE = re.compile(r"^\s*\[(\d+)\]\s+", re.MULTILINE)
PLACEHOLDER_REFERENCE_RE = re.compile(
    r"\b(?:todo|tbd|tba|citation\s+needed|placeholder\s+citation|insert\s+(?:a\s+)?citation|"
    r"lorem\s+ipsum)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ValidationFinding:
    """One deterministic manuscript-quality finding."""

    code: str
    severity: FindingSeverity
    message: str
    location: str | None = None
    remediation: str | None = None


@dataclass
class ManuscriptValidationReport:
    """Structured validation result for a complete manuscript."""

    findings: list[ValidationFinding] = field(default_factory=list)
    provenance_summary: str | None = None

    def add(
        self,
        code: str,
        severity: FindingSeverity,
        message: str,
        *,
        location: str | None = None,
        remediation: str | None = None,
    ) -> None:
        self.findings.append(
            ValidationFinding(
                code=code,
                severity=severity,
                message=message,
                location=location,
                remediation=remediation,
            )
        )

    @property
    def blocking(self) -> list[ValidationFinding]:
        return [finding for finding in self.findings if finding.severity == "blocking"]

    @property
    def warnings(self) -> list[ValidationFinding]:
        return [finding for finding in self.findings if finding.severity == "warning"]

    @property
    def infos(self) -> list[ValidationFinding]:
        return [finding for finding in self.findings if finding.severity == "info"]

    @property
    def blocking_count(self) -> int:
        return len(self.blocking)

    @property
    def warning_count(self) -> int:
        return len(self.warnings)

    @property
    def info_count(self) -> int:
        return len(self.infos)

    @property
    def is_publication_ready(self) -> bool:
        return self.blocking_count == 0

    @property
    def status(self) -> Literal["publication_ready", "review_required"]:
        return "publication_ready" if self.is_publication_ready else "review_required"

    @property
    def blocking_codes(self) -> list[str]:
        return [finding.code for finding in self.blocking]

    def summary(self) -> str:
        return (
            f"Manuscript validation: {self.blocking_count} blocking, "
            f"{self.warning_count} warning, {self.info_count} informational finding(s)."
        )

    def to_review_warnings(self, limit: int = 25) -> list[ReviewWarning]:
        """Convert findings into the public review-warning contract."""
        converted: list[ReviewWarning] = []
        severity_map: dict[FindingSeverity, Literal["critical", "warning", "info"]] = {
            "blocking": "critical",
            "warning": "warning",
            "info": "info",
        }
        for finding in self.findings[:limit]:
            message = f"Validation [{finding.severity.upper()}] {finding.code}: {finding.message}"
            if finding.location:
                message = f"{message} ({finding.location})"
            if len(message) > 1000:
                message = message[:997].rstrip() + "..."
            converted.append(
                ReviewWarning(
                    code=_review_warning_code(finding.code),
                    severity=severity_map[finding.severity],
                    message=message,
                    section_id=finding.location if _is_section_id(finding.location) else None,
                )
            )
        return converted


def _is_section_id(location: str | None) -> bool:
    return bool(location and re.fullmatch(r"[a-z][a-z0-9_]{1,39}", location))


def _review_warning_code(code: str) -> WarningCode:
    if code.startswith(("CITATION_", "UNRESOLVED_CITATION", "ORPHAN_REFERENCE")):
        return "CITATION_NEEDED"
    if code == "REFERENCE_WITHOUT_CITATION":
        return "CITATION_NEEDED"
    if code in {"REFERENCE_INCOMPLETE", "PLACEHOLDER_REFERENCE", "DUPLICATE_REFERENCE"}:
        return "REFERENCE_INCOMPLETE"
    if code.startswith(("PROVENANCE_", "UNDISCLOSED_")):
        return "CLAIM_NEEDS_REVIEW"
    if code.startswith(
        ("MISSING_METHOD", "MISSING_DATASET", "MISSING_RESULTS", "MISSING_LIMITATIONS")
    ):
        return code  # type: ignore[return-value]
    return "GENERAL_REVIEW"


def _is_body_section(section: PaperSection) -> bool:
    heading = section.heading.strip().lower()
    return not (
        section.id.lower() in ("references", "bibliography")
        or heading in ("references", "bibliography")
        or heading.endswith(" references")
    )


def _body_sections(paper: PaperDraft) -> list[PaperSection]:
    return [section for section in paper.sections if _is_body_section(section)]


def _strip_figure_markers(text: str) -> str:
    return FIGURE_MARKER_RE.sub(" ", text)


def _word_count(text: str) -> int:
    return len(re.findall(r"\b[\w'-]+\b", text))


def _expand_citation_group(group: str) -> list[int]:
    numbers: list[int] = []
    for part in group.split(","):
        part = part.strip()
        if not part:
            continue
        range_match = re.fullmatch(r"(\d+)\s*[-–—]\s*(\d+)", part)
        if range_match:
            start, end = int(range_match.group(1)), int(range_match.group(2))
            if start <= end and end - start <= 100:
                numbers.extend(range(start, end + 1))
            else:
                numbers.extend([start, end])
        elif part.isdigit():
            numbers.append(int(part))
    return numbers


def _printed_references(paper: PaperDraft) -> list[ReferenceInput]:
    """References that will actually appear in the bibliography.

    Uncited references are retained in the JSON draft for traceability but are never printed.
    References from legacy or externally supplied drafts have ``is_cited is None`` and remain.
    """
    return [reference for reference in paper.references if reference.is_cited is not False]


def _reference_signature(reference: object) -> str | None:
    title = getattr(reference, "title", None) or ""
    year = getattr(reference, "year", None)
    authors = getattr(reference, "authors", None) or []
    if not title or not year:
        return None
    first_author = authors[0].split()[-1].lower() if authors else ""
    clean_title = re.sub(r"[^\w\s]", "", title.lower()).strip()
    return f"{clean_title}::{year}::{first_author}"


def _scan_field(
    report: ManuscriptValidationReport,
    label: str,
    text: str,
    location: str | None,
) -> None:
    matches: list[LeakMatch] = scan_text_for_leakage(text)
    for match in matches[:5]:
        report.add(
            "INTERNAL_INSTRUCTION_LEAKAGE"
            if "instruction" in match.label or match.label == "prompt_residue"
            else "UNRESOLVED_PLACEHOLDER",
            "blocking",
            f'{label} contains {match.label.replace("_", " ")}: "{match.snippet}"',
            location=location,
            remediation="Remove the internal note or placeholder and express the limitation as academic prose.",
        )


def _validate_structure(report: ManuscriptValidationReport, paper: PaperDraft) -> None:
    if not paper.title.strip():
        report.add("STRUCTURE_MISSING_TITLE", "blocking", "Manuscript has no title.")

    abstract_words = _word_count(paper.abstract)
    if not paper.abstract.strip():
        report.add("STRUCTURE_MISSING_ABSTRACT", "blocking", "Manuscript has no abstract.")
    elif abstract_words < 80:
        report.add(
            "STRUCTURE_SHORT_ABSTRACT",
            "warning",
            f"Abstract contains {abstract_words} words; a submission abstract is usually 150-250 words.",
        )

    if not paper.keywords:
        report.add("STRUCTURE_MISSING_KEYWORDS", "warning", "Manuscript has no index terms.")
    elif len(paper.keywords) < 3:
        report.add(
            "STRUCTURE_FEW_KEYWORDS",
            "info",
            f"Manuscript lists {len(paper.keywords)} keyword(s); IEEE manuscripts usually list 4-6.",
        )

    body = _body_sections(paper)
    if not body:
        report.add("STRUCTURE_NO_BODY_SECTIONS", "blocking", "Manuscript has no body sections.")

    seen_ids: set[str] = set()
    seen_headings: dict[str, str] = {}
    for section in paper.sections:
        if section.id in seen_ids:
            report.add(
                "STRUCTURE_DUPLICATE_SECTION_ID",
                "blocking",
                f"Section id '{section.id}' occurs more than once.",
                location=section.id,
            )
        seen_ids.add(section.id)
        heading_key = re.sub(r"^[\d.\s]+", "", section.heading).strip().lower()
        if heading_key in seen_headings and heading_key:
            report.add(
                "STRUCTURE_DUPLICATE_HEADING",
                "warning",
                f"Heading '{section.heading}' duplicates '{seen_headings[heading_key]}'.",
                location=section.id,
            )
        elif heading_key:
            seen_headings[heading_key] = section.heading

        if (
            _is_body_section(section)
            and not section.content.strip()
            and section.state != "not_applicable"
        ):
            report.add(
                "STRUCTURE_EMPTY_SECTION",
                "blocking",
                f"Section '{section.heading}' has no content.",
                location=section.id,
            )

    if not any(
        section.id.lower() in ("references", "bibliography")
        or section.heading.strip().lower() in ("references", "bibliography")
        for section in paper.sections
    ):
        report.add(
            "STRUCTURE_REFERENCES_SECTION_ABSENT",
            "warning",
            "No References section is present; the exporter will add one from the reference list.",
        )


def _validate_authors(report: ManuscriptValidationReport, paper: PaperDraft) -> None:
    authors = paper.authors or []
    seen_names: set[str] = set()
    seen_orders: set[int] = set()
    for author in authors:
        name = author.name.strip()
        if AUTHOR_PLACEHOLDER_RE.search(name) or name.lower() in {"author", "name", "author name"}:
            report.add(
                "AUTHOR_PLACEHOLDER",
                "blocking",
                f"Author entry '{name}' is a placeholder rather than a verified author.",
                location="authors",
                remediation="Supply verified author names or remove author metadata.",
            )
        if name.lower() in seen_names:
            report.add(
                "AUTHOR_DUPLICATE",
                "warning",
                f"Author '{name}' is listed more than once.",
                location="authors",
            )
        seen_names.add(name.lower())
        if author.order in seen_orders:
            report.add(
                "AUTHOR_DUPLICATE_ORDER",
                "warning",
                f"Multiple authors use order {author.order}.",
                location="authors",
            )
        seen_orders.add(author.order)

    if paper.author_info and AUTHOR_PLACEHOLDER_RE.search(paper.author_info):
        report.add(
            "AUTHOR_PLACEHOLDER",
            "blocking",
            "Author metadata contains a placeholder name.",
            location="author_info",
        )
    if not authors and not (paper.author_info and paper.author_info.strip()):
        report.add(
            "AUTHOR_METADATA_ABSENT",
            "info",
            "No author metadata is supplied; the manuscript is treated as anonymous.",
        )


def _validate_figures(report: ManuscriptValidationReport, paper: PaperDraft) -> None:
    figures = [figure for figure in (paper.figures or []) if figure.placement_status != "omitted"]
    by_id = {figure.id: figure for figure in figures}
    by_filename = {figure.filename: figure for figure in figures}

    marker_occurrences: list[tuple[str, str, str]] = []  # (target, caption, section_id)
    for section in _body_sections(paper):
        for match in FIGURE_MARKER_RE.finditer(section.content):
            marker_occurrences.append((match.group(2).strip(), match.group(1), section.id))

    resolved_ids: list[str] = []
    for target, caption, section_id in marker_occurrences:
        figure = by_id.get(target) or by_filename.get(target)
        if figure is None and not target.startswith(("data:", "http://", "https://")):
            report.add(
                "FIGURE_TARGET_MISSING",
                "blocking",
                f"Figure marker target '{target}' does not match any figure in the manuscript.",
                location=section_id,
            )
            continue
        if figure is not None:
            resolved_ids.append(figure.id)
            if not figure.caption.strip():
                report.add(
                    "FIGURE_MISSING_CAPTION",
                    "blocking",
                    f"Figure '{figure.id}' has no caption.",
                    location=figure.id,
                )
        if not caption.strip():
            report.add(
                "FIGURE_MISSING_CAPTION",
                "blocking",
                f"A figure marker in section '{section_id}' has no caption text.",
                location=section_id,
            )

    duplicates = sorted(
        {figure_id for figure_id in resolved_ids if resolved_ids.count(figure_id) > 1}
    )
    for figure_id in duplicates:
        report.add(
            "DUPLICATE_FIGURE",
            "blocking",
            f"Figure '{figure_id}' appears more than once in the manuscript.",
            location=figure_id,
        )

    unplaced = [figure for figure in figures if figure.id not in set(resolved_ids)]
    for figure in unplaced:
        report.add(
            "FIGURE_UNPLACED",
            "blocking",
            f"Figure '{figure.id}' is supplied but does not appear in the manuscript text.",
            location=figure.id,
            remediation="Place the figure in its relevant section or mark it omitted explicitly.",
        )

    if figures:
        orders = [figure.figure_order for figure in figures]
        if len(set(orders)) != len(orders):
            report.add(
                "FIGURE_NUMBERING_DUPLICATE",
                "blocking",
                f"Figure numbers are not unique: {orders}.",
                location="figures",
            )
        elif sorted(orders) != list(range(1, len(figures) + 1)):
            report.add(
                "FIGURE_NUMBERING_NONSEQUENTIAL",
                "blocking",
                f"Figure numbers must be consecutive from 1; found {orders}.",
                location="figures",
            )

        captions = [
            re.sub(r"^(?:Fig\.?|Figure)\s*\d+[\s.:\-–—]*", "", figure.caption.strip(), flags=re.I)
            for figure in figures
        ]
        if len(set(captions)) != len(captions):
            report.add(
                "FIGURE_DUPLICATE_CAPTION",
                "warning",
                "Two or more figures share an identical caption.",
                location="figures",
            )
        for figure in figures:
            if not (figure.data_uri or figure.storage_key):
                report.add(
                    "FIGURE_ASSET_MISSING",
                    "warning",
                    f"Figure '{figure.id}' has no embedded or stored image asset.",
                    location=figure.id,
                )

    # In-text figure references must resolve to a declared figure number. Inline data-URI figures
    # without structured metadata are accepted up to the number of markers that actually appear.
    valid_numbers = {figure.figure_order for figure in figures}
    if not valid_numbers and marker_occurrences:
        valid_numbers = set(range(1, len(marker_occurrences) + 1))
    referenced_numbers: set[int] = set()
    for section in _body_sections(paper):
        text_without_markers = _strip_figure_markers(section.content)
        for match in FIGURE_REFERENCE_RE.finditer(text_without_markers):
            number = int(match.group(1))
            referenced_numbers.add(number)
            if number not in valid_numbers:
                report.add(
                    "FIGURE_REFERENCE_UNRESOLVED",
                    "blocking",
                    f"In-text reference 'Fig. {number}' has no matching figure.",
                    location=section.id,
                )
    for figure in figures:
        if figure.figure_order not in referenced_numbers:
            report.add(
                "FIGURE_NOT_REFERENCED",
                "warning",
                f"Figure {figure.figure_order} is placed but never referenced in the narrative.",
                location=figure.id,
            )

    if not figures and marker_occurrences:
        report.add(
            "FIGURE_METADATA_MISSING",
            "warning",
            "Figure markers are present but no structured figure metadata was supplied.",
            location="figures",
        )
    if marker_occurrences:
        report.add(
            "FIGURE_REGISTRY_OK",
            "info",
            f"Figure registry resolves {len(set(resolved_ids))} figure(s) across the manuscript.",
        )


def _table_blocks(text: str) -> list[list[str]]:
    blocks: list[list[str]] = []
    current: list[str] = []
    for line in text.split("\n"):
        if line.strip().startswith("|") and line.strip().endswith("|"):
            current.append(line.strip())
        elif current:
            blocks.append(current)
            current = []
    if current:
        blocks.append(current)
    return blocks


def _validate_tables(report: ManuscriptValidationReport, paper: PaperDraft) -> None:
    table_count = 0
    for section in _body_sections(paper):
        for block in _table_blocks(section.content):
            table_count += 1
            if len(block) < 2:
                report.add(
                    "TABLE_MALFORMED",
                    "blocking",
                    "A markdown table has no header separator row.",
                    location=section.id,
                )
                continue
            header_cells = [cell for cell in block[0].strip("|").split("|")]
            separator_cells = [cell for cell in block[1].strip("|").split("|")]
            if len(header_cells) != len(separator_cells):
                report.add(
                    "TABLE_MALFORMED",
                    "blocking",
                    "A markdown table header and separator have different column counts.",
                    location=section.id,
                )
                continue
            if not all(re.fullmatch(r"\s*:?-{3,}:?\s*", cell) for cell in separator_cells):
                report.add(
                    "TABLE_MALFORMED",
                    "blocking",
                    "A markdown table separator row is invalid.",
                    location=section.id,
                )
            for row in block[2:]:
                if len(row.strip("|").split("|")) != len(header_cells):
                    report.add(
                        "TABLE_COLUMN_MISMATCH",
                        "warning",
                        "A table row has a different number of columns than its header.",
                        location=section.id,
                    )
                    break

    referenced_tables: set[int] = set()
    for section in _body_sections(paper):
        for match in TABLE_REFERENCE_RE.finditer(_strip_figure_markers(section.content)):
            number = int(match.group(1))
            referenced_tables.add(number)
            if number > table_count:
                report.add(
                    "TABLE_REFERENCE_UNRESOLVED",
                    "blocking",
                    f"In-text reference 'Table {number}' has no matching table.",
                    location=section.id,
                )
    if table_count and not referenced_tables:
        report.add(
            "TABLE_NOT_REFERENCED",
            "warning",
            "The manuscript contains tables but never references them by number.",
        )
    if table_count:
        report.add("TABLE_REGISTRY_OK", "info", f"Detected {table_count} markdown table(s).")


def _display_equation_blocks(text: str) -> list[tuple[str, str, int | None]]:
    blocks: list[tuple[str, str, int | None]] = []
    for match in DISPLAY_MATH_RE.finditer(text):
        body = match.group("dollar") or match.group("bracket") or match.group("envbody") or ""
        trailing = re.match(r"\s*\((\d+)\)", text[match.end() : match.end() + 32])
        blocks.append((body.strip(), match.group(0), int(trailing.group(1)) if trailing else None))
    return blocks


def _validate_equations(report: ManuscriptValidationReport, paper: PaperDraft) -> None:
    equation_numbers: list[int] = []
    equation_blocks: list[tuple[str, str, str]] = []
    for section in _body_sections(paper):
        content = section.content
        for body, raw, number in _display_equation_blocks(content):
            equation_blocks.append((body, raw, section.id))
            if number is not None:
                equation_numbers.append(number)

        if content.count("$$") % 2 != 0:
            report.add(
                "EQUATION_UNBALANCED_DELIMITER",
                "blocking",
                "A display equation has an unmatched $$ delimiter.",
                location=section.id,
            )

        # Inline math must be balanced once display blocks are removed.
        without_display = DISPLAY_MATH_RE.sub(" ", content)
        if without_display.count("$") % 2 != 0:
            report.add(
                "EQUATION_UNBALANCED_INLINE",
                "blocking",
                "Inline math has an unmatched $ delimiter.",
                location=section.id,
            )

        environments: dict[str, int] = {}
        for match in UNBALANCED_ENV_RE.finditer(content):
            kind, name = match.group(1), match.group(2)
            environments[name] = environments.get(name, 0) + (1 if kind == "begin" else -1)
        for name, balance in environments.items():
            if balance != 0:
                report.add(
                    "EQUATION_UNBALANCED_ENVIRONMENT",
                    "blocking",
                    f"LaTeX environment '{name}' is not closed.",
                    location=section.id,
                )

        for match in EQ_REFERENCE_RE.finditer(without_display):
            number = int(match.group(1))
            if number < 1 or number > len(equation_numbers) + len(equation_blocks):
                report.add(
                    "EQUATION_REFERENCE_UNRESOLVED",
                    "blocking",
                    f"In-text reference 'Equation ({number})' has no matching display equation.",
                    location=section.id,
                )

    if not equation_blocks:
        return

    if len(equation_numbers) != len(equation_blocks):
        report.add(
            "EQUATION_UNNUMBERED",
            "warning",
            f"{len(equation_blocks) - len(equation_numbers)} display equation(s) are not numbered.",
            location="equations",
        )
    if equation_numbers:
        if len(set(equation_numbers)) != len(equation_numbers):
            report.add(
                "EQUATION_NUMBERING_DUPLICATE",
                "blocking",
                f"Equation numbers are not unique: {equation_numbers}.",
                location="equations",
            )
        elif sorted(equation_numbers) != list(range(1, len(equation_numbers) + 1)):
            report.add(
                "EQUATION_NUMBERING_NONSEQUENTIAL",
                "blocking",
                f"Equation numbers must be consecutive from 1; found {equation_numbers}.",
                location="equations",
            )

    from resbud_api.services.math_omml import validate_latex_math

    for body, _raw, section_id in equation_blocks:
        status, warning = validate_latex_math(body)
        if status == "error":
            report.add(
                "EQUATION_INVALID_LATEX",
                "blocking",
                f"Display equation cannot be rendered: {warning or 'invalid LaTeX'}.",
                location=section_id,
            )
        elif status == "warning":
            report.add(
                "EQUATION_LATEX_WARNING",
                "warning",
                f"Display equation may render imperfectly: {warning or 'LaTeX warning'}.",
                location=section_id,
            )
    report.add(
        "EQUATION_REGISTRY_OK",
        "info",
        f"Detected {len(equation_blocks)} display equation(s).",
    )


def _validate_citations(report: ManuscriptValidationReport, paper: PaperDraft) -> None:
    printed = _printed_references(paper)
    body_sections = _body_sections(paper)
    cited_numbers: set[int] = set()
    unresolved_numbers: set[int] = set()

    for section in body_sections:
        content = _strip_figure_markers(section.content)
        content = DISPLAY_MATH_RE.sub(" ", content)
        for match in CITATION_GROUP_RE.finditer(content):
            numbers = _expand_citation_group(match.group(1))
            # [0, 1] is a mathematical interval, not a citation group.
            if 0 in numbers:
                continue
            for number in numbers:
                if number < 1:
                    continue
                cited_numbers.add(number)
                if number > len(printed):
                    unresolved_numbers.add(number)

    for number in sorted(unresolved_numbers):
        report.add(
            "UNRESOLVED_CITATION",
            "blocking",
            f"In-text citation [{number}] has no matching bibliography entry.",
            location="citations",
            remediation="Remove the citation or supply verified bibliographic metadata for it.",
        )

    # Leftover symbolic citation tokens mean the reference engine did not resolve them.
    for section in body_sections:
        for match in re.finditer(
            r"\[(?:ref[-_][A-Za-z0-9_-]+|[A-Za-z]+_?\d{4})\]", section.content
        ):
            report.add(
                "UNRESOLVED_CITATION_TOKEN",
                "blocking",
                f"Unresolved citation token '{match.group(0)}' remains in section '{section.heading}'.",
                location=section.id,
            )

    numbers = [
        reference.citation_number for reference in printed if reference.citation_number is not None
    ]
    if numbers:
        if len(set(numbers)) != len(numbers):
            report.add(
                "REFERENCE_NUMBERING_DUPLICATE",
                "blocking",
                f"Bibliography numbers are not unique: {numbers}.",
                location="references",
            )
        elif sorted(numbers) != list(range(1, len(printed) + 1)):
            report.add(
                "REFERENCE_NUMBERING_NONSEQUENTIAL",
                "blocking",
                f"Bibliography numbers must be consecutive from 1; found {numbers}.",
                location="references",
            )

    for reference in printed:
        if PLACEHOLDER_REFERENCE_RE.search(reference.text or ""):
            report.add(
                "PLACEHOLDER_REFERENCE",
                "blocking",
                f"Reference [{reference.id}] contains placeholder bibliographic text.",
                location="references",
                remediation="Replace it with verified metadata or remove it.",
            )

    signatures: dict[str, str] = {}
    for reference in printed:
        signature = _reference_signature(reference)
        if signature and signature in signatures:
            report.add(
                "DUPLICATE_REFERENCE",
                "blocking",
                f"Reference [{reference.id}] duplicates [{signatures[signature]}].",
                location="references",
            )
        elif signature:
            signatures[signature] = reference.id

    for reference in printed:
        if reference.is_cited is False:
            continue
        if reference.citation_number is not None and reference.citation_number not in cited_numbers:
            report.add(
                "ORPHAN_REFERENCE",
                "warning",
                f"Reference [{reference.id}] is listed in the bibliography but never cited.",
                location="references",
            )
        elif reference.citation_number is None and printed and not cited_numbers:
            report.add(
                "REFERENCE_WITHOUT_CITATION",
                "warning",
                "The bibliography contains entries but the manuscript has no numeric citations.",
                location="references",
            )
            break

    if cited_numbers and printed:
        report.add(
            "CITATION_REGISTRY_OK",
            "info",
            f"All {len(cited_numbers)} distinct in-text citation number(s) resolve to the bibliography.",
        )


def _validate_math_and_formatting(report: ManuscriptValidationReport, paper: PaperDraft) -> None:
    for section in paper.sections:
        content = _strip_figure_markers(section.content)
        if RAW_JSON_RE.search(content):
            report.add(
                "FORMAT_RAW_STRUCTURED_OUTPUT",
                "blocking",
                "Section contains raw provider JSON instead of manuscript prose.",
                location=section.id,
            )
            continue
        for match in HTML_RESIDUE_RE.finditer(content):
            report.add(
                "FORMAT_HTML_RESIDUE",
                "warning",
                f"Section contains raw HTML markup '{match.group(0)}'.",
                location=section.id,
            )
            break
        if CONTROL_CHAR_RE.search(content):
            report.add(
                "FORMAT_CONTROL_CHARACTER",
                "warning",
                "Section contains control characters that may render incorrectly.",
                location=section.id,
            )
        if LITERAL_NEWLINE_RE.search(content):
            report.add(
                "FORMAT_LITERAL_NEWLINE",
                "warning",
                "Section contains a literal backslash-n sequence that may render as text.",
                location=section.id,
            )
        long_token = LONG_TOKEN_RE.search(content)
        if long_token:
            report.add(
                "FORMAT_LONG_UNBROKEN_TOKEN",
                "warning",
                f"Section contains an unbroken token of {len(long_token.group(0))} characters.",
                location=section.id,
            )
        if content.count("**") % 2 != 0:
            report.add(
                "FORMAT_UNBALANCED_EMPHASIS",
                "warning",
                "Section has an unmatched bold-emphasis marker.",
                location=section.id,
            )


def _validate_cross_references(report: ManuscriptValidationReport, paper: PaperDraft) -> None:
    body_count = len(_body_sections(paper))
    for section in _body_sections(paper):
        for match in SECTION_REFERENCE_RE.finditer(_strip_figure_markers(section.content)):
            number = int(match.group(1))
            if number < 1 or number > body_count:
                report.add(
                    "CROSS_REFERENCE_SECTION_UNRESOLVED",
                    "warning",
                    f"Reference to Section {number} exceeds the {body_count} body section(s).",
                    location=section.id,
                )


def _validate_provenance(
    report: ManuscriptValidationReport,
    paper: PaperDraft,
    brief: ResearchBrief | None,
) -> None:
    assessment = assess_provenance(brief)
    report.provenance_summary = assessment.summary()
    if not assessment.requires_disclosure:
        report.add("PROVENANCE_MEASURED", "info", assessment.summary())
        return

    coverage = provenance_disclosure_coverage(paper, brief)
    missing: list[str] = []
    for location in ("abstract", "methodology", "results", "limitations"):
        if coverage.get(location) is False:
            missing.append(location)
    if missing:
        report.add(
            "UNDISCLOSED_PROVENANCE",
            "blocking",
            (
                f"Result provenance is classified as {assessment.disclosure_category}, but the "
                f"following locations do not disclose it: {', '.join(missing)}."
            ),
            location="provenance",
            remediation="State explicitly that the results are simulated, illustrative, hypothetical, or unverified.",
        )
    else:
        report.add(
            "PROVENANCE_DISCLOSED",
            "info",
            f"{assessment.disclosure_category.capitalize()} result provenance is disclosed in the abstract, methodology, results, and limitations.",
        )


def validate_manuscript(
    paper: PaperDraft,
    brief: ResearchBrief | None = None,
    *,
    for_export: bool = False,
) -> ManuscriptValidationReport:
    """Run the complete final-manuscript validation pipeline."""
    report = ManuscriptValidationReport()

    _validate_structure(report, paper)
    _validate_authors(report, paper)
    _validate_figures(report, paper)
    _validate_tables(report, paper)
    _validate_equations(report, paper)
    _validate_citations(report, paper)
    _validate_math_and_formatting(report, paper)
    _validate_cross_references(report, paper)
    if brief is not None:
        _validate_provenance(report, paper, brief)
    else:
        report.add(
            "PROVENANCE_NOT_ASSESSED",
            "info",
            "No research brief was supplied; result provenance cannot be classified.",
        )

    for label, text, location in _iter_text_fields(paper):
        _scan_field(report, label, text, location)

    if for_export:
        # The export path sanitizes notes before validation; any remaining leakage is a hard bug.
        residual = [
            finding
            for finding in report.findings
            if finding.code in ("INTERNAL_INSTRUCTION_LEAKAGE", "UNRESOLVED_PLACEHOLDER")
        ]
        for finding in residual:
            report.add(
                "EXPORT_BLOCKED_LEAKAGE",
                "blocking",
                "Export sanitization failed to remove an internal instruction or placeholder.",
                location=finding.location,
            )

    return report


def _iter_text_fields(paper: PaperDraft) -> Iterable[tuple[str, str, str | None]]:
    yield ("Title", paper.title, None)
    yield ("Abstract", paper.abstract, None)
    yield ("Keywords", ", ".join(paper.keywords), None)
    if paper.author_info:
        yield ("Author information", paper.author_info, "author_info")
    if paper.affiliation:
        yield ("Affiliation", paper.affiliation, "affiliation")
    for section in paper.sections:
        yield (f"Section '{section.heading}'", section.content, section.id)
    for figure in paper.figures or []:
        yield (f"Figure caption '{figure.id}'", figure.caption, figure.id)
        if figure.description:
            yield (f"Figure description '{figure.id}'", figure.description, figure.id)
    for reference in paper.references:
        yield (f"Reference [{reference.id}]", reference.text, "references")


def validate_text_safety(text: str, label: str = "text") -> list[ValidationFinding]:
    """Validate a single fragment (for section regeneration) for leakage and placeholders."""
    findings = [
        ValidationFinding(
            code="INTERNAL_INSTRUCTION_LEAKAGE",
            severity="blocking",
            message=f'{label} contains internal instruction text: "{match.snippet}"',
        )
        for match in scan_text_for_leakage(text)
    ]
    return findings


def validate_generated_section(section: PaperSection) -> list[ValidationFinding]:
    """Run the safety gate on a single regenerated section."""
    return validate_text_safety(section.content, f"Section '{section.heading}'")


def has_blocking_text_leakage(text: str) -> bool:
    """Public convenience wrapper used by legacy generation paths."""
    return has_blocking_leakage(text)
