"""Academic Markdown-to-Document translation engine for DOCX and PDF compilation.

Provides a robust, token-based conversion layer separating structural document models
from Markdown prose, enforcing hierarchical section numbering, authentic typographic styles,
Unicode font embedding, and zero Markdown token leakage.
"""

from __future__ import annotations

import base64
import html
import io
import logging
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import latex2mathml.converter

# fixmyslop-ignore[deps/phantom-import] Top-level import provided by mathml2omml-as package
import matplotlib
import matplotlib.pyplot as plt
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor
from PIL import Image as PILImage
from PIL import ImageFile
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image as RLImage
from reportlab.platypus import KeepTogether, Paragraph, Preformatted, Spacer, Table, TableStyle

from resbud_api.services.chart_generator import render_academic_chart_from_spec
from resbud_api.services.image_processor import decode_image_source, process_image_for_document
from resbud_api.services.math_omml import (
    insert_omml_into_paragraph,
    repair_latex_control_chars,
)
from resbud_api.templates.ieee_conference import (
    format_ieee_heading_2,
    format_ieee_heading_3,
)
from resbud_api.templates.ieeetran_research_article import (
    IEEETRAN_TEMPLATE_ID,
    format_ieeetran_figure_caption,
    format_ieeetran_heading_2,
    format_ieeetran_heading_3,
    format_ieeetran_table_caption,
)

matplotlib.use("Agg")
plt.rcParams["mathtext.fontset"] = "stix"
plt.rcParams["font.family"] = "STIXGeneral"
ImageFile.LOAD_TRUNCATED_IMAGES = True

logger = logging.getLogger(__name__)

# --- Data Structures for Parsed Markdown Elements ---


@dataclass
class InlineSpan:
    kind: Literal["text", "bold", "italic", "bold_italic", "code", "link", "math", "footnote_ref"]
    content: str
    target: str | None = None  # for links / footnote id


@dataclass
class HeadingBlock:
    level: int  # 2, 3, 4
    title: str


@dataclass
class ParagraphBlock:
    spans: list[InlineSpan]


@dataclass
class ListBlock:
    ordered: bool
    items: list[list[InlineSpan]]
    start_num: int = 1


@dataclass
class BlockquoteBlock:
    spans: list[InlineSpan]


@dataclass
class CodeBlock:
    language: str
    code: str


@dataclass
class TableBlock:
    headers: list[str]
    rows: list[list[str]]


@dataclass
class FigureBlock:
    caption: str
    src: str


@dataclass
class ChartBlock:
    spec: str


@dataclass
class EquationBlockNode:
    latex: str
    display_type: Literal["display", "extracted_inline", "environment"] = "display"
    equation_id: str | None = None
    normalized_latex: str | None = None
    rendering_status: Literal["ok", "warning", "error"] = "ok"
    validation_error: str | None = None


# Backward-compatible alias for existing callers
MathBlock = EquationBlockNode

# Canonical AST aliases
ParagraphNode = ParagraphBlock
HeadingNode = HeadingBlock
ListNode = ListBlock
TableNode = TableBlock
FigureNode = FigureBlock
ChartNode = ChartBlock
CodeBlockNode = CodeBlock
BlockquoteNode = BlockquoteBlock


MarkdownBlock = (
    HeadingBlock
    | ParagraphBlock
    | ListBlock
    | BlockquoteBlock
    | CodeBlock
    | TableBlock
    | FigureBlock
    | ChartBlock
    | EquationBlockNode
)

# --- Inline Token Regex ---

INLINE_TOKEN_RE = re.compile(
    r"(?P<code>`[^`\n]+`)|"
    r"(?P<escaped_dollar>\\\$)|"
    r"(?P<math_display>\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\])|"
    r"(?P<math_paren>\\\([\s\S]*?\\\))|"
    r"(?P<math_dollar>(?<!\\)\$(?!\s)((?:[^$\n\\]|\\.)+?)(?<!\s)\$(?!\d))|"
    r"(?P<footnote_ref>\[\^[A-Za-z0-9_-]+\])|"
    r"(?P<bold_italic>\*\*\*[^*]+\*\*\*|___[^_]+___)|"
    r"(?P<bold>\*\*[^*]+\*\*|__[^_]+__)|"
    r"(?P<italic>\*[^*\n]+\*|(?<=\s)_[^_\n]+_(?=\s|[.,;:!?]|$))|"
    r"(?P<link>\[[^\]]+\]\([^)]+\))"
)

BLOCK_MATH_PATTERN = re.compile(
    r"^(?:\$\$([\s\S]*?)\$\$|\\\[([\s\S]*?)\\\]|\\begin\{(?:equation|align|aligned|gather|matrix|pmatrix|bmatrix|vmatrix|cases)\*?}([\s\S]*?)\\end\{(?:equation|align|aligned|gather|matrix|pmatrix|bmatrix|vmatrix|cases)\*?})$"
)

FIGURE_TAG_PATTERN = re.compile(r"!\[([\s\S]*?)\]\(((?:data:[^)\s]+|https?://[^)\s]+|[^)\s]+))\)")

MATH_EXTRACT_RE = re.compile(
    r"(?P<code>`[^`\n]+`)|"
    r"(?P<escaped_dollar>\\\$)|"
    r"(?P<math_env>\\begin\{(?:equation|align|aligned|gather|matrix|pmatrix|bmatrix|vmatrix|cases)\*?\}[\s\S]*?\\end\{(?:equation|align|aligned|gather|matrix|pmatrix|bmatrix|vmatrix|cases)\*?\})|"
    r"(?P<math_display>\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\])|"
    r"(?P<math_paren>\\\([\s\S]*?\\\))|"
    r"(?P<math_dollar>(?<!\\)\$(?!\s)((?:[^$\n\\]|\\.)+?)(?<!\s)\$(?!\d))"
)


def is_valid_inline_math(content: str) -> bool:
    """Validate whether an extracted dollar span is genuine math or accidental currency/prose."""
    c = content.strip()
    if not c:
        return False
    # If it contains any LaTeX macro, math symbol, superscript, subscript, or relation, it is math
    if re.search(r"[\\[\]{}|^_=+<>~±×÷·≤≥≠≈∈∉⊂⊆∪∩∂∇√∑∏∫]|/(?![a-zA-Z])", c):
        return True
    # If multiple words with ordinary English words and no math characters, likely prose or currency range
    words = c.split()
    if len(words) > 1:
        has_prose_words = any(re.match(r"^[a-zA-Z]{2,}$", w) for w in words)
        if has_prose_words and not any(ch in c for ch in r"\^_=+<>~±×÷·≤≥≠≈∈∉⊂⊆∪∩∂∇√∑∏∫"):
            return False
    return True


def clean_math_source(raw: str) -> str:
    """Strip outer delimiters while preserving inner LaTeX source."""
    c = raw.strip()
    if (c.startswith("$$") and c.endswith("$$") and len(c) >= 4) or (
        c.startswith(r"\[") and c.endswith(r"\]") and len(c) >= 4
    ):
        return c[2:-2].strip()
    if c.startswith(r"\(") and c.endswith(r"\)") and len(c) >= 4:
        return c[2:-2].strip()
    if c.startswith("$") and c.endswith("$") and len(c) >= 2:
        return c[1:-1].strip()
    return c


def normalize_math_latex(latex_str: str) -> str:
    """Normalize LaTeX expression for broad compatibility."""
    normalized = latex_str.strip()
    if "&" in normalized and ("aligned" in normalized or "align" in normalized):
        normalized = re.sub(r"\\begin\{(?:align|aligned)\*?\}", r"\\begin{matrix}", normalized)
        normalized = re.sub(r"\\end\{(?:align|aligned)\*?\}", r"\\end{matrix}", normalized)
        normalized = re.sub(r"&=", "=", normalized)
    return normalized


def validate_math_latex(latex_str: str) -> tuple[Literal["ok", "warning", "error"], str | None]:
    """Validate LaTeX mathematical syntax against standard math engines."""
    clean = latex_str.strip()
    if not clean:
        return "error", "Empty mathematical expression"

    brace_depth = 0
    for char in clean:
        if char == "{":
            brace_depth += 1
        elif char == "}":
            brace_depth -= 1
            if brace_depth < 0:
                return "error", "Unbalanced closing brace '}' in expression"
    if brace_depth != 0:
        return "error", f"Unclosed opening brace '{{' (unbalanced by {brace_depth})"

    if re.search(
        r"\\begin\{(?:matrix|pmatrix|bmatrix|vmatrix|cases|align|aligned|gather)\*?\}", clean
    ):
        sanitized = clean
        if "&" in sanitized and ("aligned" in sanitized or "align" in sanitized):
            sanitized = re.sub(r"\\begin\{(?:align|aligned)\*?\}", r"\\begin{matrix}", sanitized)
            sanitized = re.sub(r"\\end\{(?:align|aligned)\*?\}", r"\\end{matrix}", sanitized)
            sanitized = re.sub(r"&=", "=", sanitized)
        try:
            latex2mathml.converter.convert(sanitized)
            return "ok", None
        except Exception as e:
            return "warning", f"Unsupported environment syntax: {e}"

    try:
        from matplotlib.mathtext import MathTextParser

        mathtext_clean = clean.replace(r"\text", r"\rm").replace(r"\parallel", r"\Vert")
        parser = MathTextParser("path")
        parser.parse(f"${mathtext_clean}$")
        return "ok", None
    except Exception as e:
        return "warning", f"Unsupported mathematical syntax: {e}"


def create_equation_block_node(
    raw_latex: str,
    display_type: Literal["display", "extracted_inline", "environment"] = "display",
    equation_id: str | None = None,
) -> EquationBlockNode:
    """Factory creating an EquationBlockNode with validation and normalization."""
    clean = clean_math_source(raw_latex)
    norm = normalize_math_latex(clean)
    status, err = validate_math_latex(clean)

    assigned_id = equation_id
    if not assigned_id:
        tag_m = re.search(r"\\tag\{([^{}]+)\}", clean)
        if tag_m:
            assigned_id = tag_m.group(1).strip("()")

    return EquationBlockNode(
        latex=clean,
        display_type=display_type,
        equation_id=assigned_id,
        normalized_latex=norm,
        rendering_status=status,
        validation_error=err,
    )


def clean_pre_equation_prose(text: str) -> str:
    """Format and clean prose preceding an extracted standalone equation."""
    cleaned = text.strip()
    if not cleaned or cleaned in (".", ",", ";", ":", "!", "?"):
        return ""
    cleaned = re.sub(r"[,;]+$", "", cleaned).strip()
    if re.search(
        r"\b(?:calculated|defined|written|expressed|represented|formulated|given)\s+as$",
        cleaned,
        re.IGNORECASE,
    ):
        cleaned = re.sub(r"\s+as$", " as follows:", cleaned, flags=re.IGNORECASE)
    elif re.search(r"\bas$", cleaned, re.IGNORECASE):
        cleaned = re.sub(r"\bas$", "as follows:", cleaned, flags=re.IGNORECASE)
    elif re.search(
        r"\b(?:is|given by|satisfies|satisfying|becomes|yields|minimizes the loss)$",
        cleaned,
        re.IGNORECASE,
    ):
        if not cleaned.endswith(":"):
            cleaned += ":"
    return cleaned


def clean_post_equation_prose(text: str) -> str:
    """Format and clean prose following an extracted standalone equation."""
    cleaned = text.strip()
    if not cleaned or cleaned in (".", ",", ";", ":", "!", "?"):
        return ""
    stripped_period = cleaned.startswith(".")
    cleaned = re.sub(r"^[.,;:\s]+", "", cleaned).strip()
    if not cleaned or cleaned in (".", ",", ";", ":", "!", "?"):
        return ""
    if stripped_period and len(cleaned) >= 2 and cleaned[0].islower():
        cleaned = cleaned[0].upper() + cleaned[1:]
    return cleaned


def _strip_post_equation_punctuation(blocks: list[MarkdownBlock]) -> list[MarkdownBlock]:
    """Strip leading sentence-punctuation artifacts in paragraphs immediately after EquationBlockNode."""
    cleaned_blocks: list[MarkdownBlock] = []
    for blk in blocks:
        if (
            cleaned_blocks
            and isinstance(cleaned_blocks[-1], EquationBlockNode)
            and isinstance(blk, ParagraphBlock)
            and blk.spans
        ):
            first_span = blk.spans[0]
            if first_span.kind == "text":
                had_period = first_span.content.lstrip().startswith(".")
                stripped = re.sub(r"^[.,;:\s]+", "", first_span.content)
                if had_period and len(stripped) >= 2 and stripped[0].islower():
                    stripped = stripped[0].upper() + stripped[1:]
                first_span.content = stripped
                if not first_span.content and len(blk.spans) == 1:
                    continue
        cleaned_blocks.append(blk)
    return cleaned_blocks


def is_big_equation(m: re.Match[str], full_text: str) -> bool:
    """Determine whether a regex math match represents a standalone/display equation
    or should remain inline within its paragraph prose.

    Adheres strictly to author delimiters and semantic structure:
    - $$...$$, \\[...\\], and \\begin{...} are display mathematics.
    - Multiline equations with explicit \\\\ line breaks are display mathematics.
    - Standalone equations occupying an entire paragraph are display mathematics.
    - Complete standalone equation definitions embedded in prose (with equality,
      structural math operators, and substantial length) are extracted as display blocks.
    - Inline variables ($x$, $\\alpha$, $k_1$, $f(t,d)$) strictly remain inline within prose.
    """
    if m.lastgroup in ("math_display", "math_env"):
        return True

    raw = m.group(0)
    if raw.startswith("$$") or raw.startswith(r"\["):
        return True

    # Multiline math with LaTeX newline breaks or environments embedded within parens/dollars
    if r"\\" in raw or re.search(r"\\begin\{[a-zA-Z0-9*]+\}", raw):
        return True

    # Standalone equation occupying the entire paragraph
    if full_text.strip() == raw.strip():
        return True

    inner = clean_math_source(raw)

    # Complete standalone equation definitions embedded in prose
    # (e.g. "... is defined as $O(S) = \prod_{i=1}^n f(P_i, C_i)$, where ...")
    if (
        any(rel in inner for rel in ("=", ":=", r"\equiv", r"\approx"))
        and len(inner) >= 15
        and any(op in inner for op in (r"\sum", r"\prod", r"\int", r"\frac", r"\sqrt"))
    ):
        return True

    # Author inline delimiters ($...$ and \(...\)) strictly remain inline
    return False


def extract_equation_blocks_from_paragraph(text: str) -> list[MarkdownBlock]:
    """Split paragraph text ONLY on display/big mathematical expressions,

    producing alternating ParagraphBlock (with preserved inline math spans)
    and EquationBlockNode (for display math blocks).
    Ensures inline math symbols remain within paragraph text without line breaks.
    """
    big_matches = [
        m
        for m in MATH_EXTRACT_RE.finditer(text)
        if m.lastgroup not in ("code", "escaped_dollar") and is_big_equation(m, text)
    ]

    if not big_matches:
        return [ParagraphBlock(spans=parse_inline_spans(text.strip()))]

    blocks: list[MarkdownBlock] = []
    cursor = 0
    for m in big_matches:
        pre_text = text[cursor : m.start()].strip()
        if pre_text:
            cleaned_pre = clean_pre_equation_prose(pre_text)
            if cleaned_pre:
                blocks.append(ParagraphBlock(spans=parse_inline_spans(cleaned_pre)))

        raw_math = m.group(0)
        display_type: Literal["display", "extracted_inline", "environment"] = (
            "environment"
            if (m.lastgroup == "math_env" or re.search(r"\\begin\{[a-zA-Z0-9*]+\}", raw_math))
            else "display"
        )
        trailing_rest = text[m.end() :]
        num_match = re.match(r"^\s*\(([0-9]+)\)", trailing_rest)
        assigned_eq_id = None
        if num_match:
            assigned_eq_id = num_match.group(1)
            cursor = m.end() + num_match.end()
        else:
            cursor = m.end()

        eq_node = create_equation_block_node(
            raw_math, display_type=display_type, equation_id=assigned_eq_id
        )
        blocks.append(eq_node)

    trailing_text = text[cursor:].strip()
    if trailing_text:
        cleaned_post = clean_post_equation_prose(trailing_text)
        if cleaned_post:
            blocks.append(ParagraphBlock(spans=parse_inline_spans(cleaned_post)))

    return _strip_post_equation_punctuation(blocks)


def parse_inline_spans(text: str) -> list[InlineSpan]:
    """Parse text into typed inline formatting spans without dropping content."""
    spans: list[InlineSpan] = []
    last_idx = 0
    for match in INLINE_TOKEN_RE.finditer(text):
        start, end = match.span()
        if start > last_idx:
            plain = text[last_idx:start]
            if plain:
                spans.append(InlineSpan(kind="text", content=plain))

        kind = match.lastgroup
        raw = match.group(0)
        if kind == "escaped_dollar":
            spans.append(InlineSpan(kind="text", content="$"))
        elif kind in ("math", "math_display", "math_paren", "math_dollar"):
            clean = raw
            if (raw.startswith("$$") and raw.endswith("$$")) or (
                raw.startswith(r"\[") and raw.endswith(r"\]")
            ):
                clean = raw[2:-2].strip()
            elif raw.startswith(r"\(") and raw.endswith(r"\)"):
                clean = raw[2:-2].strip()
            elif raw.startswith("$") and raw.endswith("$"):
                clean = raw[1:-1].strip()
            if kind == "math_dollar" and not is_valid_inline_math(clean):
                spans.append(InlineSpan(kind="text", content=raw))
            else:
                spans.append(InlineSpan(kind="math", content=clean))
        elif kind == "code":
            spans.append(InlineSpan(kind="code", content=raw[1:-1]))
        elif kind == "footnote_ref":
            fn_id = raw[2:-1].strip()
            spans.append(InlineSpan(kind="footnote_ref", content=fn_id, target=fn_id))
        elif kind == "bold_italic":
            spans.append(InlineSpan(kind="bold_italic", content=raw[3:-3]))
        elif kind == "bold":
            spans.append(InlineSpan(kind="bold", content=raw[2:-2]))
        elif kind == "italic":
            spans.append(InlineSpan(kind="italic", content=raw[1:-1]))
        elif kind == "link":
            m = re.match(r"\[([^\]]+)\]\(([^)]+)\)", raw)
            if m:
                spans.append(InlineSpan(kind="link", content=m.group(1), target=m.group(2)))
            else:
                spans.append(InlineSpan(kind="text", content=raw))
        last_idx = end

    if last_idx < len(text):
        spans.append(InlineSpan(kind="text", content=text[last_idx:]))
    return spans


def clean_heading_text(raw_heading: str) -> str:
    """Strip Markdown hashes and existing manual hierarchical numbering from a heading string."""
    cleaned = raw_heading.strip()
    # Strip leading markdown hashes (#, ##, ###, ####)
    cleaned = re.sub(r"^#+\s*", "", cleaned).strip()
    # Strip leading manual hierarchical numbers like 1, 1., 1.1, 1.1., 1.1.1, etc.
    cleaned = re.sub(r"^\d+(?:\.\d+)*\.?\s*", "", cleaned).strip()
    return cleaned


def format_hierarchical_heading(title: str, indices: list[int]) -> str:
    """Format a heading with consistent hierarchical numbering (e.g. 1. Introduction, 1.1 Background)."""
    clean = clean_heading_text(title)
    if not indices:
        return clean
    if len(indices) == 1:
        return f"{indices[0]}. {clean}"
    prefix = ".".join(str(i) for i in indices)
    return f"{prefix} {clean}"


def normalize_markdown_tables(text: str) -> str:
    """Normalize markdown tables: expand collapsed rows '| |' and detach leading/trailing prose."""
    if not re.search(r"\|\s*:?-{2,}:?\s*\|", text):
        return text

    # Expand collapsed table rows: "| |" -> "|\n|"
    expanded = re.sub(r"\|\s*\|\s*", "|\n| ", text)

    lines = expanded.split("\n")
    new_lines: list[str] = []

    for line in lines:
        stripped = line.strip()
        if "|" in stripped:
            first_pipe = stripped.find("|")
            last_pipe = stripped.rfind("|")
            # If line has at least two pipes and prose before or after
            if first_pipe < last_pipe and (first_pipe > 0 or last_pipe < len(stripped) - 1):
                prose_lead = stripped[:first_pipe].strip()
                tbl_part = stripped[first_pipe : last_pipe + 1].strip()
                prose_trail = stripped[last_pipe + 1 :].strip()
                if prose_lead:
                    new_lines.append(prose_lead)
                    new_lines.append("")
                new_lines.append(tbl_part)
                if prose_trail:
                    new_lines.append("")
                    new_lines.append(prose_trail)
                continue

        new_lines.append(line)

    return "\n".join(new_lines)


def split_long_paragraphs(text: str, max_chars: int = 800) -> str:
    """Split monolithic paragraphs (> 800 chars) into natural academic paragraphs at sentence boundaries."""
    paras = text.split("\n\n")
    new_paras: list[str] = []

    for p in paras:
        p_str = p.strip()
        if len(p_str) <= max_chars or "```" in p_str or "|" in p_str:
            new_paras.append(p_str)
            continue

        sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", p_str)
        curr_chunk: list[str] = []
        curr_len = 0

        for sent in sentences:
            curr_chunk.append(sent)
            curr_len += len(sent)
            if curr_len >= 550:
                new_paras.append(" ".join(curr_chunk))
                curr_chunk = []
                curr_len = 0
        if curr_chunk:
            if new_paras and curr_len < 200:
                new_paras[-1] += " " + " ".join(curr_chunk)
            else:
                new_paras.append(" ".join(curr_chunk))

    return "\n\n".join(new_paras)


def _repair_json_math_escapes(text: str) -> str:
    """Repair common LaTeX commands corrupted when JSON decoders turn \\t, \\f, \\b, \\r into control chars."""
    return repair_latex_control_chars(text)


def _split_inline_headings(text: str) -> str:
    """Separate inline Markdown subheadings (e.g. '...prose. ### Heading Next sentence...') onto their own blocks."""
    # Move mid-paragraph ### / #### markers onto a new paragraph block
    res = re.sub(r"(?<=[^\n#])\s+(#{2,4}\s+)", r"\n\n\1", text)
    lines = res.split("\n")
    out_lines: list[str] = []
    sentence_starter = re.compile(
        r"^(.{8,75}?)\s+((?:The|This|We|To|Upon|Each|Our|In|A|An|For|Given|When|As|By|Here|All|Both|Such|These|Those|Although|However|Furthermore|Specifically|Additionally)\s+[a-zA-Z].*)$"
    )
    for line in lines:
        m_h = re.match(r"^(#{2,4})\s+(.+)$", line.strip())
        if m_h and len(m_h.group(2)) > 90:
            hashes = m_h.group(1)
            body = m_h.group(2).strip()
            m_split = sentence_starter.match(body)
            if m_split:
                out_lines.append(f"{hashes} {m_split.group(1).strip()}")
                out_lines.append("")
                out_lines.append(m_split.group(2).strip())
                continue
        out_lines.append(line)
    return "\n".join(out_lines)


def normalize_markdown_content(content: str) -> str:
    """Normalize markdown content before block parsing:
    - Repairs unescaped LaTeX control characters.
    - Separates inline ### subheadings onto dedicated heading lines.
    - Normalizes embedded and collapsed markdown tables.
    - Isolates embedded figures onto their own block lines.
    - Splits monolithic paragraph walls into readable academic paragraphs.
    """
    if not content:
        return ""

    # 0. Repair accidental control chars in math and separate inline subheadings
    normalized = _repair_json_math_escapes(content)
    normalized = _split_inline_headings(normalized)

    # 1. Normalize markdown tables
    normalized = normalize_markdown_tables(normalized)

    # 2. Isolate embedded markdown figures onto their own lines if wrapped in prose
    normalized = re.sub(
        r"(?<=[^\n])\s*(!\[[^\]]+\]\([^)]+\))\s*(?=[^\n])",
        r"\n\n\1\n\n",
        normalized,
    )

    # 3. Split overly long monolithic prose blocks
    normalized = split_long_paragraphs(normalized)

    return normalized


_FOOTNOTE_DEF_LINE_RE = re.compile(r"^\[\^([A-Za-z0-9_-]+)\]:\s*(.+)$")

_PUBLICATION_STATEMENT_LABELS: tuple[str, ...] = (
    "Data Availability.",
    "Supplementary Material.",
    "Supplementary Materials.",
    "Funding.",
    "Conflict of Interest.",
    "Competing Interests.",
    "Acknowledgments.",
    "Acknowledgements.",
    "Acknowledgment.",
)


def extract_markdown_footnotes(content: str) -> tuple[str, dict[str, str]]:
    """Extract markdown footnote definitions ``[^id]: text`` from section content.

    Returns ``(content_without_definitions, {id: text})`` while preserving inline
    ``[^id]`` markers in the prose.
    """
    if not content or "[^" not in content:
        return content, {}
    definitions: dict[str, str] = {}
    kept_lines: list[str] = []
    lines = content.splitlines()
    i = 0
    while i < len(lines):
        m = _FOOTNOTE_DEF_LINE_RE.match(lines[i].strip())
        if m:
            fn_id = m.group(1).strip()
            fn_parts = [m.group(2).strip()]
            i += 1
            while i < len(lines) and (lines[i].startswith("    ") or lines[i].startswith("\t")):
                fn_parts.append(lines[i].strip())
                i += 1
            definitions[fn_id] = " ".join(p for p in fn_parts if p)
            continue
        kept_lines.append(lines[i])
        i += 1
    return "\n".join(kept_lines), definitions


def _split_publication_statement(text: str) -> tuple[str, str] | None:
    """Return (label, remainder) if prose starts with a bold-run-in publication label."""
    stripped = text.strip()
    for label in _PUBLICATION_STATEMENT_LABELS:
        if stripped.startswith(label):
            return label, stripped[len(label) :].lstrip()
    return None


def _is_numeric_table_cell(text: str) -> bool:
    """Detect statistical/numeric cell values for right-aligned booktabs columns."""
    clean = text.strip()
    if not clean:
        return False
    if clean in ("—", "-", "–", "N/A", "n/a"):
        return True
    # Matches numbers like +0.354***, −0.004+, 802, 196,212, 30.2%, 451 / 113, (0.12), <0.001
    return bool(
        re.match(
            r"^[+\-−~≈<>≤≥(]*\d[\d,.\s/]*(?:%|x|×)?[)+*†‡]*$",
            clean,
        )
    )


def parse_markdown_blocks(content: str) -> list[MarkdownBlock]:
    """Parse section Markdown content into structured academic document blocks."""
    blocks: list[MarkdownBlock] = []
    cleaned_content, _ = extract_markdown_footnotes(content)
    content = normalize_markdown_content(cleaned_content)
    has_h2_markers = bool(re.search(r"^##\s+", content, re.MULTILINE))
    lines = content.split("\n")
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        trimmed = line.strip()

        if not trimmed:
            i += 1
            continue

        # 1. Fenced Code Block (```lang ... ```)
        if trimmed.startswith("```"):
            lang = trimmed[3:].strip()
            code_lines: list[str] = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1  # skip closing fence

            code_text = "\n".join(code_lines)
            if lang.lower() == "chart":
                blocks.append(ChartBlock(spec=code_text))
            else:
                blocks.append(CodeBlock(language=lang, code=code_text))
            continue

        # 2. Block Math ($$...$$ or \[...\])
        if BLOCK_MATH_PATTERN.match(trimmed) or (
            trimmed.startswith("$$") and trimmed.endswith("$$") and len(trimmed) > 4
        ):
            clean_math = clean_math_source(trimmed)
            eq_num = None
            if i + 1 < n and re.match(r"^\([0-9]+\)$", lines[i + 1].strip()):
                eq_num = lines[i + 1].strip()[1:-1]
                i += 1
            blocks.append(
                create_equation_block_node(clean_math, display_type="display", equation_id=eq_num)
            )
            i += 1
            continue

        # Multiline block math starting with $$ or \[
        if trimmed in ("$$", r"\["):
            closing = "$$" if trimmed == "$$" else r"\]"
            math_lines: list[str] = []
            i += 1
            while i < n and lines[i].strip() != closing:
                math_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1
            raw_math = "\n".join(math_lines).strip()
            eq_num = None
            if i < n and re.match(r"^\([0-9]+\)$", lines[i].strip()):
                eq_num = lines[i].strip()[1:-1]
                i += 1
            blocks.append(
                create_equation_block_node(raw_math, display_type="display", equation_id=eq_num)
            )
            continue

        # Multiline block environment \begin{env} ... \end{env}
        env_match = re.match(r"^\\begin\{([a-zA-Z0-9*]+)\}", trimmed)
        if env_match:
            env_name = env_match.group(1)
            math_lines = [lines[i]]
            if not trimmed.endswith(f"\\end{{{env_name}}}"):
                i += 1
                while i < n and f"\\end{{{env_name}}}" not in lines[i]:
                    math_lines.append(lines[i])
                    i += 1
                if i < n:
                    math_lines.append(lines[i])
                    i += 1
            else:
                i += 1
            raw_math = "\n".join(math_lines).strip()
            eq_num = None
            if i < n and re.match(r"^\([0-9]+\)$", lines[i].strip()):
                eq_num = lines[i].strip()[1:-1]
                i += 1
            blocks.append(
                create_equation_block_node(raw_math, display_type="environment", equation_id=eq_num)
            )
            continue

        # 3. Figure (![caption](src))
        fig_match = FIGURE_TAG_PATTERN.match(trimmed)
        if fig_match and fig_match.end() == len(trimmed):
            blocks.append(
                FigureBlock(caption=fig_match.group(1).strip(), src=fig_match.group(2).strip())
            )
            i += 1
            continue

        # 4. Markdown Table (| header | header |)
        if trimmed.startswith("|") and trimmed.endswith("|"):
            table_lines: list[str] = []
            while i < n and lines[i].strip().startswith("|") and lines[i].strip().endswith("|"):
                table_lines.append(lines[i].strip())
                i += 1
            if len(table_lines) >= 2:
                # Parse headers and rows
                raw_rows: list[list[str]] = []
                for tline in table_lines:
                    if "---" in tline:
                        continue
                    cells = [c.strip() for c in tline.strip("|").split("|")]
                    raw_rows.append(cells)
                if raw_rows:
                    headers = raw_rows[0]
                    rows = raw_rows[1:]
                    blocks.append(TableBlock(headers=headers, rows=rows))
                continue

        # 5. Headings (## Subsection, ###/#### Sub-subsection)
        heading_match = re.match(r"^(#{1,6})\s+(.*)$", trimmed)
        if heading_match:
            hash_count = len(heading_match.group(1))
            heading_title = clean_heading_text(heading_match.group(2))
            if has_h2_markers:
                level = 2 if hash_count <= 2 else 3
            else:
                level = 2 if hash_count <= 3 else 3
            blocks.append(HeadingBlock(level=level, title=heading_title))
            i += 1
            continue

        # 6. Blockquote (> quote)
        if trimmed.startswith(">"):
            quote_lines: list[str] = []
            while i < n and lines[i].strip().startswith(">"):
                quote_lines.append(re.sub(r"^>\s*", "", lines[i].strip()))
                i += 1
            quote_text = " ".join(quote_lines)
            blocks.append(BlockquoteBlock(spans=parse_inline_spans(quote_text)))
            continue

        # 7. Unordered List (* item, - item, + item)
        if re.match(r"^[*+-]\s+", trimmed):
            list_items: list[list[InlineSpan]] = []
            while i < n and re.match(r"^[*+-]\s+", lines[i].strip()):
                item_text = re.sub(r"^[*+-]\s+", "", lines[i].strip())
                list_items.append(parse_inline_spans(item_text))
                i += 1
            blocks.append(ListBlock(ordered=False, items=list_items))
            continue

        # 8. Ordered List (1. item, 2. item)
        m_list = re.match(r"^(\d+)\.\s+", trimmed)
        if m_list:
            list_items = []
            start_num = int(m_list.group(1))
            while i < n and re.match(r"^\d+\.\s+", lines[i].strip()):
                item_text = re.sub(r"^\d+\.\s+", "", lines[i].strip())
                list_items.append(parse_inline_spans(item_text))
                i += 1
            blocks.append(ListBlock(ordered=True, items=list_items, start_num=start_num))
            continue

        # 9. Regular Paragraph (accumulate until blank line or next block element)
        para_lines: list[str] = []
        while (
            i < n
            and lines[i].strip()
            and not lines[i].strip().startswith("```")
            and not lines[i].strip().startswith("#")
            and not lines[i].strip().startswith(">")
            and not (lines[i].strip().startswith("|") and lines[i].strip().endswith("|"))
            and not re.match(r"^[*+-]\s+", lines[i].strip())
            and not re.match(r"^\d+\.\s+", lines[i].strip())
            and not BLOCK_MATH_PATTERN.match(lines[i].strip())
            and not re.match(r"^\\begin\{[a-zA-Z0-9*]+\}", lines[i].strip())
            and not (
                FIGURE_TAG_PATTERN.match(lines[i].strip())
                and (m := FIGURE_TAG_PATTERN.match(lines[i].strip())) is not None
                and m.end() == len(lines[i].strip())
            )
            and lines[i].strip() not in ("$$", r"\[")
        ):
            para_lines.append(lines[i].strip())
            i += 1

        if para_lines:
            para_text = " ".join(para_lines)
            if FIGURE_TAG_PATTERN.search(para_text):
                last_idx = 0
                for f_match in FIGURE_TAG_PATTERN.finditer(para_text):
                    start, end = f_match.span()
                    before = para_text[last_idx:start].strip()
                    if before:
                        blocks.extend(extract_equation_blocks_from_paragraph(before))
                    blocks.append(
                        FigureBlock(
                            caption=f_match.group(1).strip(),
                            src=f_match.group(2).strip(),
                        )
                    )
                    last_idx = end
                after = para_text[last_idx:].strip()
                if after:
                    blocks.extend(extract_equation_blocks_from_paragraph(after))
            else:
                blocks.extend(extract_equation_blocks_from_paragraph(para_text))
        else:
            # Defensive progress guarantee so malformed markdown can never wedge the parser.
            i += 1

    return _strip_post_equation_punctuation(blocks)


# --- DOCX Rendering Support ---


def _switch_docx_columns(document: Any, num_cols: int, space_twips: int = 240) -> None:
    """Insert a continuous Word section break switching between 1-column and 2-column flow."""
    sec = document.add_section(WD_SECTION.CONTINUOUS)
    sec.page_width = Inches(8.5)
    sec.page_height = Inches(11.0)
    sec.top_margin = Inches(0.72)
    sec.bottom_margin = Inches(0.75)
    sec.left_margin = Inches(0.68)
    sec.right_margin = Inches(0.68)
    sectPr = sec._sectPr
    cols = sectPr.xpath("./w:cols")
    col_elem = cols[0] if cols else OxmlElement("w:cols")
    if not cols:
        sectPr.append(col_elem)
    col_elem.set(qn("w:num"), str(num_cols))
    col_elem.set(qn("w:space"), str(space_twips))
    col_elem.set(qn("w:equalWidth"), "1")


def render_blocks_to_docx(
    document: Any,
    blocks: list[MarkdownBlock],
    section_index: int,
    numbered: bool = True,
    academic_font: str = "Times New Roman",
    two_column: bool = False,
    template_id: str = "default",
    figure_lookup: dict[str, Any] | None = None,
    equation_counter: int = 1,
    footnote_callback: Any | None = None,
    figure_counter: list[int] | None = None,
    table_counter: list[int] | None = None,
) -> int:
    """Render structured Markdown blocks into a Word document with hierarchical numbering."""
    sub_index = 0
    subsub_index = 0
    is_ieee_conf = template_id == "ieee_conference"
    is_ieeetran = template_id == IEEETRAN_TEMPLATE_ID
    is_ieee = is_ieee_conf or is_ieeetran
    body_size_pt = 10.0 if is_ieee else (9.5 if two_column else 10.5)
    h2_size_pt = 10.0 if two_column else 11.0
    h3_size_pt = 10.0 if is_ieee else (9.5 if two_column else 10.5)
    max_fig_width = 3.48 if is_ieeetran else (3.2 if two_column else 5.5)
    caption_size = 10.0 if is_ieeetran else (8.5 if two_column else 9.5)

    idx = 0
    n_blocks = len(blocks)
    while idx < n_blocks:
        block = blocks[idx]
        if isinstance(block, HeadingBlock):
            if block.level == 2:
                sub_index += 1
                subsub_index = 0
                if is_ieeetran:
                    title_text = (
                        format_ieeetran_heading_2(sub_index, block.title)
                        if numbered
                        else block.title
                    )
                elif is_ieee_conf:
                    title_text = (
                        format_ieee_heading_2(sub_index, block.title) if numbered else block.title
                    )
                else:
                    title_text = (
                        f"{section_index}.{sub_index} {block.title}" if numbered else block.title
                    )
                h_para = document.add_heading(title_text, level=2)
                h_para.paragraph_format.space_before = Pt(
                    10 if is_ieeetran else (8 if two_column else 10)
                )
                h_para.paragraph_format.space_after = Pt(
                    4 if is_ieeetran else (2 if two_column else 3)
                )
                h_para.paragraph_format.first_line_indent = Pt(0)
                h_para.paragraph_format.keep_with_next = True
                _ensure_runs_font(
                    h_para,
                    academic_font,
                    bold=not is_ieee,
                    italic=is_ieee,
                    size_pt=h2_size_pt,
                )
            else:
                subsub_index += 1
                if is_ieeetran:
                    title_text = (
                        format_ieeetran_heading_3(subsub_index, block.title)
                        if numbered
                        else f"{block.title.rstrip(':')}:"
                    )
                    # In IEEEtran (2607.01904v3.pdf), level-3 headings are 2em-indented italic run-in labels
                    if idx + 1 < n_blocks and isinstance(blocks[idx + 1], ParagraphBlock):
                        next_para = blocks[idx + 1]
                        assert isinstance(next_para, ParagraphBlock)
                        p = document.add_paragraph()
                        p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                        p.paragraph_format.line_spacing = Pt(12.0)
                        p.paragraph_format.first_line_indent = Pt(20.0)
                        p.paragraph_format.space_before = Pt(3)
                        p.paragraph_format.space_after = Pt(0.5)
                        run_in_spans = [
                            InlineSpan(kind="italic", content=title_text),
                            InlineSpan(kind="text", content=" "),
                        ] + next_para.spans
                        _render_spans_to_docx_paragraph(
                            p,
                            run_in_spans,
                            academic_font,
                            size_pt=body_size_pt,
                            footnote_callback=footnote_callback,
                        )
                        idx += 2
                        continue
                    h_para = document.add_heading(title_text, level=3)
                    h_para.paragraph_format.first_line_indent = Pt(20.0)
                    h_para.paragraph_format.space_before = Pt(4)
                    h_para.paragraph_format.space_after = Pt(1)
                    h_para.paragraph_format.keep_with_next = True
                    _ensure_runs_font(
                        h_para,
                        academic_font,
                        bold=False,
                        italic=True,
                        size_pt=h3_size_pt,
                    )
                    idx += 1
                    continue

                if is_ieee_conf:
                    title_text = (
                        format_ieee_heading_3(subsub_index, block.title)
                        if numbered
                        else block.title
                    )
                else:
                    title_text = (
                        f"{section_index}.{sub_index}.{subsub_index} {block.title}"
                        if numbered
                        else block.title
                    )
                h_para = document.add_heading(title_text, level=3)
                h_para.paragraph_format.space_before = Pt(6 if two_column else 8)
                h_para.paragraph_format.space_after = Pt(2)
                h_para.paragraph_format.keep_with_next = True
                _ensure_runs_font(
                    h_para,
                    academic_font,
                    bold=not is_ieee,
                    italic=True,
                    size_pt=h3_size_pt,
                )

        elif isinstance(block, ParagraphBlock):
            plain_text = "".join(span.content for span in block.spans).strip()
            is_table_caption = bool(
                re.match(r"^(?:TABLE|Table)\s+[IVXLCDM0-9]+[\s.:\-–—]", plain_text)
            )
            p = document.add_paragraph()
            if is_table_caption:
                if is_ieeetran:
                    if table_counter is not None:
                        table_counter[0] += 1
                        t_num = table_counter[0]
                    else:
                        t_num = 1
                    prefix, title_part = format_ieeetran_table_caption(t_num, plain_text)
                    formatted_cap = f"{prefix} {title_part}" if title_part else prefix
                    p.paragraph_format.alignment = (
                        WD_ALIGN_PARAGRAPH.CENTER
                        if len(formatted_cap) <= 50
                        else WD_ALIGN_PARAGRAPH.LEFT
                    )
                    p.paragraph_format.first_line_indent = Pt(0)
                    p.paragraph_format.line_spacing = Pt(12.0)
                    p.paragraph_format.keep_with_next = True
                    p.paragraph_format.space_before = Pt(6)
                    p.paragraph_format.space_after = Pt(3)
                    _render_spans_to_docx_paragraph(
                        p,
                        [InlineSpan(kind="text", content=formatted_cap)],
                        academic_font,
                        size_pt=caption_size,
                        footnote_callback=footnote_callback,
                    )
                    idx += 1
                    continue
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p.paragraph_format.keep_with_next = True
                p.paragraph_format.space_before = Pt(6)
                p.paragraph_format.space_after = Pt(2)
            elif is_ieeetran:
                p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                p.paragraph_format.line_spacing = Pt(12.0)
                p.paragraph_format.first_line_indent = Pt(10.0)
                p.paragraph_format.space_after = Pt(0.5)
                pub_split = _split_publication_statement(plain_text)
                if pub_split is not None and not any(
                    s.kind in ("bold", "bold_italic", "math") for s in block.spans
                ):
                    pub_label, pub_rest = pub_split
                    pub_spans = [InlineSpan(kind="bold", content=pub_label)]
                    if pub_rest:
                        pub_spans.append(InlineSpan(kind="text", content=f" {pub_rest}"))
                    _render_spans_to_docx_paragraph(
                        p,
                        pub_spans,
                        academic_font,
                        size_pt=body_size_pt,
                        footnote_callback=footnote_callback,
                    )
                    idx += 1
                    continue
            else:
                p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                p.paragraph_format.line_spacing = 1.12 if two_column else 1.15
                p.paragraph_format.space_after = Pt(4 if two_column else 6)
            _render_spans_to_docx_paragraph(
                p,
                block.spans,
                academic_font,
                size_pt=body_size_pt,
                footnote_callback=footnote_callback,
            )

        elif isinstance(block, ListBlock):
            style_name = "List Number" if block.ordered else "List Bullet"
            for _item_idx, item_spans in enumerate(block.items, start=block.start_num):
                p = document.add_paragraph(style=style_name)
                p.paragraph_format.space_after = Pt(1 if is_ieeetran else 2)
                p.paragraph_format.space_before = Pt(1)
                p.paragraph_format.line_spacing = Pt(12.0) if is_ieeetran else 1.1
                _render_spans_to_docx_paragraph(
                    p,
                    item_spans,
                    academic_font,
                    size_pt=body_size_pt,
                    footnote_callback=footnote_callback,
                )

        elif isinstance(block, BlockquoteBlock):
            p = document.add_paragraph()
            p.paragraph_format.left_indent = Inches(0.25 if two_column else 0.4)
            p.paragraph_format.right_indent = Inches(0.25 if two_column else 0.4)
            p.paragraph_format.line_spacing = (
                Pt(12.0) if is_ieeetran else (1.12 if two_column else 1.15)
            )
            p.paragraph_format.space_before = Pt(3 if two_column else 4)
            p.paragraph_format.space_after = Pt(4 if two_column else 6)
            _render_spans_to_docx_paragraph(
                p,
                block.spans,
                academic_font,
                force_italic=True,
                size_pt=body_size_pt,
                footnote_callback=footnote_callback,
            )

        elif isinstance(block, CodeBlock):
            p = document.add_paragraph()
            p.paragraph_format.left_indent = Inches(0.15 if two_column else 0.25)
            p.paragraph_format.space_before = Pt(3 if two_column else 4)
            p.paragraph_format.space_after = Pt(4 if two_column else 6)
            run = p.add_run(block.code)
            run.font.name = "Consolas"
            run.font.size = Pt(8.5 if two_column else 9.0)
            run.font.color.rgb = RGBColor(0x22, 0x22, 0x22)

        elif isinstance(block, (MathBlock, EquationBlockNode)):
            assigned_eq_num = block.equation_id
            if not assigned_eq_num:
                assigned_eq_num = str(equation_counter)
                equation_counter += 1
            elif assigned_eq_num.isdigit():
                equation_counter = max(equation_counter, int(assigned_eq_num) + 1)

            _render_numbered_equation_to_docx(
                document,
                block.latex,
                academic_font,
                equation_number=assigned_eq_num,
                two_column=two_column,
                status=block.rendering_status,
                error_msg=block.validation_error,
                col_width_in=3.48 if is_ieeetran else None,
                num_size_pt=10.0 if is_ieeetran else None,
            )

        elif isinstance(block, TableBlock):
            num_cols = max([len(block.headers)] + [len(r) for r in block.rows] + [1])
            is_wide_table = is_ieeetran and num_cols >= 6
            if is_wide_table:
                _switch_docx_columns(document, num_cols=1)
            _render_table_to_docx(
                document,
                block.headers,
                block.rows,
                academic_font,
                max_width_in=(
                    7.14
                    if is_wide_table
                    else (3.48 if is_ieeetran else (3.2 if two_column else 6.0))
                ),
                font_size_pt=9.0 if is_ieeetran else (8.5 if two_column else 9.5),
                booktabs=is_ieeetran,
            )
            if is_wide_table:
                _switch_docx_columns(document, num_cols=2, space_twips=240)

        elif isinstance(block, FigureBlock):
            fig_obj = (figure_lookup or {}).get(block.src)
            if fig_obj is not None:
                is_full = getattr(fig_obj, "column_span", "column_width") == "full_width"
                img_src = getattr(fig_obj, "data_uri", None) or block.src
                caption_text = getattr(fig_obj, "caption", None) or block.caption
            else:
                is_full = "full_width" in block.src or "full_width" in block.caption.lower()
                img_src = block.src
                caption_text = block.caption

            if is_ieeetran:
                if figure_counter is not None:
                    figure_counter[0] += 1
                    f_num = figure_counter[0]
                else:
                    f_num = 1
                if not re.match(r"^Fig\.\s*\d+:", caption_text.strip()):
                    caption_text = format_ieeetran_figure_caption(f_num, caption_text)

            if is_ieeetran and is_full:
                _switch_docx_columns(document, num_cols=1)
                fig_w = 7.14
            else:
                fig_w = 6.2 if is_full else max_fig_width

            _render_figure_src_to_docx(
                document,
                img_src,
                caption_text,
                academic_font,
                max_width_in=fig_w,
                caption_size_pt=caption_size,
                figure_lookup=figure_lookup,
                ieeetran_caption=is_ieeetran,
            )
            if is_ieeetran and is_full:
                _switch_docx_columns(document, num_cols=2, space_twips=240)

        elif isinstance(block, ChartBlock):
            is_full_chart = (
                "panels" in block.spec.lower() or "full_width: true" in block.spec.lower()
            )
            chart_bytes = render_academic_chart_from_spec(block.spec, full_width=is_full_chart)
            if chart_bytes:
                caption = "Figure: Quantitative Benchmark Results"
                for c_line in block.spec.split("\n"):
                    if c_line.strip().lower().startswith("title:"):
                        caption = f"Figure: {c_line.split(':', 1)[1].strip()}"
                        break
                if is_ieeetran:
                    if figure_counter is not None:
                        figure_counter[0] += 1
                        f_num = figure_counter[0]
                    else:
                        f_num = 1
                    caption = format_ieeetran_figure_caption(f_num, caption)
                if is_ieeetran and is_full_chart:
                    _switch_docx_columns(document, num_cols=1)
                    chart_w = 7.10
                else:
                    chart_w = 6.2 if is_full_chart else max_fig_width
                _render_figure_bytes_to_docx(
                    document,
                    chart_bytes,
                    caption,
                    academic_font,
                    max_width_in=chart_w,
                    caption_size_pt=caption_size,
                    ieeetran_caption=is_ieeetran,
                )
                if is_ieeetran and is_full_chart:
                    _switch_docx_columns(document, num_cols=2, space_twips=240)
        idx += 1

    return equation_counter


def _render_numbered_equation_to_docx(
    document: Any,
    latex_str: str,
    font_name: str,
    equation_number: str | None = None,
    two_column: bool = False,
    status: Literal["ok", "warning", "error"] = "ok",
    error_msg: str | None = None,
    col_width_in: float | None = None,
    num_size_pt: float | None = None,
) -> None:
    """Render a display equation centered within the column with right-aligned (N) in Word."""
    if not equation_number:
        p = document.add_paragraph()
        p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(4 if two_column else 6)
        p.paragraph_format.space_after = Pt(4 if two_column else 6)
        _render_math_to_docx(
            p,
            latex_str,
            font_name,
            is_display=True,
            status=status,
            error_msg=error_msg,
        )
        return

    # IEEE 2-column: column width is 3.48 in (IEEEtran) or 3.45 in (conference)
    if col_width_in is not None:
        col_num_in = 0.34
        col_math_in = max(1.0, col_width_in - col_num_in)
    else:
        col_math_in = 3.05 if two_column else 5.8
        col_num_in = 0.40 if two_column else 0.7
    math_twips = int(col_math_in * 1440)
    num_twips = int(col_num_in * 1440)
    total_twips = math_twips + num_twips

    tbl = document.add_table(rows=1, cols=2)
    tbl.autofit = False
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER

    # Update tblGrid so LibreOffice and Word honor asymmetric fixed column widths
    tblGrid = tbl._tbl.find(qn("w:tblGrid"))
    if tblGrid is not None:
        grid_cols = tblGrid.findall(qn("w:gridCol"))
        if len(grid_cols) == 2:
            grid_cols[0].set(qn("w:w"), str(math_twips))
            grid_cols[1].set(qn("w:w"), str(num_twips))

    tblPr = tbl._tbl.tblPr
    tblPr.append(parse_xml(f'<w:tblW {nsdecls("w")} w:w="{total_twips}" w:type="dxa"/>'))
    tblPr.append(parse_xml(f'<w:tblLayout {nsdecls("w")} w:type="fixed"/>'))
    tblBorders = parse_xml(
        f"<w:tblBorders {nsdecls('w')}>"
        '<w:top w:val="none"/>'
        '<w:left w:val="none"/>'
        '<w:bottom w:val="none"/>'
        '<w:right w:val="none"/>'
        '<w:insideH w:val="none"/>'
        '<w:insideV w:val="none"/>'
        "</w:tblBorders>"
    )
    tblPr.append(tblBorders)
    tblCellMar = parse_xml(
        f"<w:tblCellMar {nsdecls('w')}>"
        '<w:top w:w="0" w:type="dxa"/>'
        '<w:left w:w="0" w:type="dxa"/>'
        '<w:bottom w:w="0" w:type="dxa"/>'
        '<w:right w:w="0" w:type="dxa"/>'
        "</w:tblCellMar>"
    )
    tblPr.append(tblCellMar)

    cell_math = tbl.cell(0, 0)
    cell_num = tbl.cell(0, 1)
    cell_math.width = Inches(col_math_in)
    cell_num.width = Inches(col_num_in)

    tcPr_math = cell_math._tc.get_or_add_tcPr()
    tcPr_num = cell_num._tc.get_or_add_tcPr()
    tcPr_math.append(
        parse_xml(f'<w:tcW {nsdecls("w")} w:w="{int(col_math_in * 1440)}" w:type="dxa"/>')
    )
    tcPr_num.append(
        parse_xml(f'<w:tcW {nsdecls("w")} w:w="{int(col_num_in * 1440)}" w:type="dxa"/>')
    )
    tcPr_math.append(parse_xml(f'<w:vAlign {nsdecls("w")} w:val="center"/>'))
    tcPr_num.append(parse_xml(f'<w:vAlign {nsdecls("w")} w:val="center"/>'))

    p_math = cell_math.paragraphs[0]
    p_math.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_math.paragraph_format.line_spacing = 1.0
    p_math.paragraph_format.space_before = Pt(2)
    p_math.paragraph_format.space_after = Pt(2)

    # Split multiline aligned/gather/split equations into stacked OMML lines so they fit 2-col width
    clean_eq = latex_str.strip()
    env_m = re.match(
        r"^(?:\$\$|\\\[)?\s*\\begin\{(align|aligned|gather|split|multline)\*?\}([\s\S]*?)\\end\{\1\*?\}\s*(?:\$\$|\\\])?$",
        clean_eq,
    )
    if env_m and r"\\" in env_m.group(2):
        eq_lines = [
            re.sub(r"&", " ", ln).strip() for ln in env_m.group(2).split(r"\\") if ln.strip()
        ]
        for l_idx, eq_line in enumerate(eq_lines):
            target_p = p_math if l_idx == 0 else cell_math.add_paragraph()
            target_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            target_p.paragraph_format.line_spacing = 1.0
            target_p.paragraph_format.space_before = Pt(1)
            target_p.paragraph_format.space_after = Pt(1)
            _render_math_to_docx(
                target_p,
                eq_line,
                font_name,
                is_display=True,
                status=status,
                error_msg=error_msg,
            )
    else:
        _render_math_to_docx(
            p_math,
            latex_str,
            font_name,
            is_display=True,
            status=status,
            error_msg=error_msg,
        )

    p_num = cell_num.paragraphs[0]
    p_num.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_num.paragraph_format.line_spacing = 1.0
    p_num.paragraph_format.space_before = Pt(2)
    p_num.paragraph_format.space_after = Pt(2)
    clean_num = equation_number.strip("()")
    r_num = p_num.add_run(f"({clean_num})")
    r_num.font.name = font_name
    r_num.font.size = Pt(num_size_pt if num_size_pt is not None else (9.5 if two_column else 10.0))
    r_num.font.color.rgb = RGBColor(0, 0, 0)
    _apply_font_to_run(r_num, font_name)


def _render_math_to_docx(
    paragraph: Any,
    latex_str: str,
    font_name: str,
    is_display: bool = True,
    status: Literal["ok", "warning", "error"] = "ok",
    error_msg: str | None = None,
    equation_number: str | None = None,
) -> None:
    """Render LaTeX equation into Word paragraph using native OMML."""
    insert_omml_into_paragraph(
        paragraph,
        latex_str,
        is_display=is_display,
        equation_number=equation_number,
    )


def _render_spans_to_docx_paragraph(
    paragraph: Any,
    spans: list[InlineSpan],
    font_name: str,
    force_italic: bool = False,
    size_pt: float = 10.5,
    footnote_callback: Any | None = None,
) -> None:
    pure_black = RGBColor(0, 0, 0)
    for span in spans:
        if span.kind == "math":
            _render_math_to_docx(paragraph, span.content, font_name, is_display=False)
            continue
        if span.kind == "footnote_ref":
            if footnote_callback is not None:
                footnote_callback(paragraph, span.content)
            else:
                run = paragraph.add_run(span.content)
                run.font.name = font_name
                run.font.size = Pt(max(6.0, size_pt * 0.7))
                run.font.superscript = True
                run.font.color.rgb = pure_black
                _apply_font_to_run(run, font_name)
            continue

        run = paragraph.add_run(span.content)
        span_font = "Courier New" if span.kind == "code" else font_name
        run.font.name = span_font
        code_size = max(8.0, size_pt - 1.0)
        run.font.size = Pt(code_size) if span.kind == "code" else Pt(size_pt)
        run.font.color.rgb = pure_black

        if span.kind in ("bold", "bold_italic"):
            run.font.bold = True
        if span.kind in ("italic", "bold_italic") or force_italic:
            run.font.italic = True
        _apply_font_to_run(run, span_font)


def _apply_font_to_rPr(rPr: Any, font_name: str) -> None:
    """Explicitly assign Unicode font to w:rFonts and remove Office Theme overrides."""
    if rPr is None:
        return
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.append(rFonts)
    # Remove theme font overrides so Word does not substitute Calibri/Aptos from Office Theme
    for key in list(rFonts.attrib.keys()):
        if "Theme" in key or "theme" in key:
            del rFonts.attrib[key]
    rFonts.set(qn("w:ascii"), font_name)
    rFonts.set(qn("w:hAnsi"), font_name)
    rFonts.set(qn("w:cs"), font_name)
    rFonts.set(qn("w:eastAsia"), font_name)


def _apply_font_to_run(run: Any, font_name: str) -> None:
    """Set font name on run and its underlying XML rPr."""
    run.font.name = font_name
    rPr = run._r.get_or_add_rPr()
    _apply_font_to_rPr(rPr, font_name)


def _ensure_runs_font(
    paragraph: Any,
    font_name: str,
    bold: bool = False,
    italic: bool = False,
    size_pt: float = 11,
) -> None:
    pure_black = RGBColor(0, 0, 0)
    for run in paragraph.runs:
        run.font.name = font_name
        run.font.color.rgb = pure_black
        run.font.bold = bold
        run.font.italic = italic
        run.font.size = Pt(size_pt)
        _apply_font_to_run(run, font_name)


def _compute_proportional_col_widths(
    all_rows: list[list[str]], num_cols: int, total_width: float
) -> list[float]:
    """Allocate table column widths proportionally to content/header length with sensible minimums."""
    if num_cols <= 0:
        return []
    weights = [1.0] * num_cols
    for c_idx in range(num_cols):
        max_token = 4
        for r_idx, row in enumerate(all_rows):
            if c_idx < len(row):
                txt = row[c_idx].strip()
                # Header words & longest word determine wrap pressure
                longest_word = max((len(w) for w in txt.split()), default=1)
                cap = min(len(txt), 18) if r_idx == 0 else min(len(txt), 14)
                max_token = max(max_token, longest_word, cap)
        weights[c_idx] = float(max_token)
    total_w = sum(weights) or float(num_cols)
    min_col = total_width * (0.12 if num_cols >= 4 else 0.18)
    raw = [max(min_col, total_width * (w / total_w)) for w in weights]
    scale = total_width / sum(raw)
    return [w * scale for w in raw]


def _render_table_to_docx(
    document: Any,
    headers: list[str],
    rows: list[list[str]],
    font_name: str,
    max_width_in: float = 6.0,
    font_size_pt: float = 9.5,
    booktabs: bool = False,
) -> None:
    try:
        all_rows = [headers] + rows
        num_cols = max(len(r) for r in all_rows)
        table = document.add_table(rows=len(all_rows), cols=num_cols)
        if not booktabs:
            table.style = "Table Grid"
        table.autofit = False
        table.alignment = WD_TABLE_ALIGNMENT.CENTER

        total_twips = int(max_width_in * 1440)
        tblPr = table._tbl.tblPr
        tblPr.append(parse_xml(f'<w:tblW {nsdecls("w")} w:w="{total_twips}" w:type="dxa"/>'))
        tblPr.append(parse_xml(f'<w:tblLayout {nsdecls("w")} w:type="fixed"/>'))

        if booktabs:
            # Booktabs rules: 0.8pt (sz="6") top/bottom, zero vertical/inside borders
            tblBorders = parse_xml(
                f"<w:tblBorders {nsdecls('w')}>"
                '<w:top w:val="single" w:sz="6" w:space="0" w:color="000000"/>'
                '<w:left w:val="none"/>'
                '<w:bottom w:val="single" w:sz="6" w:space="0" w:color="000000"/>'
                '<w:right w:val="none"/>'
                '<w:insideH w:val="none"/>'
                '<w:insideV w:val="none"/>'
                "</w:tblBorders>"
            )
            tblPr.append(tblBorders)
            tblCellMar = parse_xml(
                f"<w:tblCellMar {nsdecls('w')}>"
                '<w:top w:w="28" w:type="dxa"/>'
                '<w:left w:w="40" w:type="dxa"/>'
                '<w:bottom w:w="28" w:type="dxa"/>'
                '<w:right w:w="40" w:type="dxa"/>'
                "</w:tblCellMar>"
            )
            tblPr.append(tblCellMar)

        col_widths_in = _compute_proportional_col_widths(all_rows, num_cols, max_width_in)
        tblGrid = table._tbl.find(qn("w:tblGrid"))
        if tblGrid is not None:
            grid_cols = tblGrid.findall(qn("w:gridCol"))
            for c_idx, gc in enumerate(grid_cols):
                if c_idx < len(col_widths_in):
                    gc.set(qn("w:w"), str(int(col_widths_in[c_idx] * 1440)))
        eff_font_pt = (
            font_size_pt
            if booktabs
            else (
                min(font_size_pt, 7.5) if (max_width_in < 4.0 and num_cols >= 5) else font_size_pt
            )
        )

        # Detect right-aligned numeric columns for booktabs tables
        col_is_numeric: list[bool] = []
        for c_idx in range(num_cols):
            data_vals = [r[c_idx].strip() for r in rows if c_idx < len(r) and r[c_idx].strip()]
            col_is_numeric.append(
                bool(data_vals)
                and c_idx > 0
                and sum(1 for v in data_vals if _is_numeric_table_cell(v))
                >= max(1, len(data_vals) // 2 + 1)
            )

        for r_idx, row in enumerate(all_rows):
            for c_idx, cell_text in enumerate(row):
                if c_idx < num_cols:
                    cell = table.cell(r_idx, c_idx)
                    cell.text = ""
                    cw_in = col_widths_in[c_idx]
                    cell.width = Inches(cw_in)
                    tcPr = cell._tc.get_or_add_tcPr()
                    tcPr.append(
                        parse_xml(f'<w:tcW {nsdecls("w")} w:w="{int(cw_in * 1440)}" w:type="dxa"/>')
                    )
                    if booktabs and r_idx == 0:
                        # 0.5pt (sz="4") midrule under header row
                        tcPr.append(
                            parse_xml(
                                f"<w:tcBorders {nsdecls('w')}>"
                                '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
                                "</w:tcBorders>"
                            )
                        )
                    p = cell.paragraphs[0]
                    if booktabs:
                        p.paragraph_format.alignment = (
                            WD_ALIGN_PARAGRAPH.RIGHT
                            if col_is_numeric[c_idx]
                            else WD_ALIGN_PARAGRAPH.LEFT
                        )
                        p.paragraph_format.first_line_indent = Pt(0)
                        p.paragraph_format.space_before = Pt(1.5 if r_idx == 0 else 0.5)
                        p.paragraph_format.space_after = Pt(2.0 if r_idx == 0 else 0.5)
                        p.paragraph_format.line_spacing = Pt(10.0)
                        spans = parse_inline_spans(cell_text.strip())
                        _render_spans_to_docx_paragraph(p, spans, font_name, size_pt=eff_font_pt)
                    else:
                        p.paragraph_format.space_before = Pt(2)
                        p.paragraph_format.space_after = Pt(2)
                        p.paragraph_format.line_spacing = 1.05
                        r = p.add_run(cell_text)
                        r.font.name = font_name
                        r.font.size = Pt(eff_font_pt)
                        r.font.color.rgb = RGBColor(0, 0, 0)
                        if r_idx == 0:
                            r.font.bold = True
                        _apply_font_to_run(r, font_name)
    except Exception as exc:
        logger.warning("Failed to render table to DOCX: %s", exc)


def _render_figure_bytes_to_docx(
    document: Any,
    img_bytes: bytes,
    caption: str,
    font_name: str,
    max_width_in: float = 5.5,
    caption_size_pt: float = 9.5,
    ieeetran_caption: bool = False,
) -> None:
    try:
        max_w_pt = max_width_in * 72.0
        max_h_pt = 420.0 if max_width_in > 4.0 else 330.0
        processed = process_image_for_document(
            img_bytes, max_width_pt=max_w_pt, max_height_pt=max_h_pt
        )
        if processed is not None:
            buf, target_w_pt, target_h_pt = processed
            target_w_in = target_w_pt / 72.0
            target_h_in = target_h_pt / 72.0

            p = document.add_paragraph()
            p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.first_line_indent = Pt(0)
            p.paragraph_format.line_spacing = 1.0
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.keep_with_next = True
            run = p.add_run()
            run.add_picture(buf, width=Inches(target_w_in), height=Inches(target_h_in))

            caption_p = document.add_paragraph()
            if ieeetran_caption:
                caption_p.paragraph_format.alignment = (
                    WD_ALIGN_PARAGRAPH.CENTER
                    if len(caption.strip()) <= 50
                    else WD_ALIGN_PARAGRAPH.LEFT
                )
                caption_p.paragraph_format.first_line_indent = Pt(0)
                caption_p.paragraph_format.line_spacing = Pt(12.0)
                caption_p.paragraph_format.space_before = Pt(3)
                caption_p.paragraph_format.space_after = Pt(6)
                _render_spans_to_docx_paragraph(
                    caption_p,
                    parse_inline_spans(caption),
                    font_name,
                    size_pt=caption_size_pt,
                )
            else:
                caption_p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
                caption_p.paragraph_format.space_before = Pt(2)
                caption_p.paragraph_format.space_after = Pt(3)
                c_run = caption_p.add_run(caption)
                c_run.font.name = font_name
                c_run.font.size = Pt(caption_size_pt)
                c_run.font.italic = True
                c_run.font.color.rgb = RGBColor(0x33, 0x33, 0x33)
            return
    except Exception as exc:
        logger.warning("Failed to render figure bytes to DOCX: %s", exc)

    p = document.add_paragraph()
    p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run(f"[{caption}]")
    run.font.name = font_name
    run.font.italic = True


def _render_figure_src_to_docx(
    document: Any,
    img_src: str,
    caption: str,
    font_name: str,
    max_width_in: float = 5.5,
    caption_size_pt: float = 9.5,
    figure_lookup: dict[str, Any] | None = None,
    ieeetran_caption: bool = False,
) -> None:
    img_bytes = decode_image_source(img_src)
    if img_bytes is None and figure_lookup and img_src in figure_lookup:
        fig_obj = figure_lookup[img_src]
        img_bytes = decode_image_source(getattr(fig_obj, "data_uri", "") or "")

    if img_bytes is not None:
        _render_figure_bytes_to_docx(
            document,
            img_bytes,
            caption,
            font_name,
            max_width_in=max_width_in,
            caption_size_pt=caption_size_pt,
            ieeetran_caption=ieeetran_caption,
        )
    else:
        p = document.add_paragraph()
        p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(f"[{caption}]")
        run.font.name = font_name
        run.font.italic = True


# --- PDF Rendering Support & TrueType Font Discovery ---

_REGISTERED_PDF_FONT: str | None = None


def setup_reportlab_academic_fonts() -> str:
    """Locate and register TrueType Unicode serif fonts with ReportLab.

    Returns the registered font family name ('AcademicSerif' or 'Times-Roman').
    """
    global _REGISTERED_PDF_FONT
    if _REGISTERED_PDF_FONT is not None:
        return _REGISTERED_PDF_FONT

    font_candidates = [
        # True Microsoft Times New Roman (msttcorefonts on Linux)
        (
            "/usr/share/fonts/truetype/msttcorefonts/Times_New_Roman.ttf",
            "/usr/share/fonts/truetype/msttcorefonts/Times_New_Roman_Bold.ttf",
            "/usr/share/fonts/truetype/msttcorefonts/Times_New_Roman_Italic.ttf",
            "/usr/share/fonts/truetype/msttcorefonts/Times_New_Roman_Bold_Italic.ttf",
        ),
        (
            "/usr/share/fonts/truetype/msttcorefonts/times.ttf",
            "/usr/share/fonts/truetype/msttcorefonts/timesbd.ttf",
            "/usr/share/fonts/truetype/msttcorefonts/timesi.ttf",
            "/usr/share/fonts/truetype/msttcorefonts/timesbi.ttf",
        ),
        # Windows system fonts
        (
            "C:/Windows/Fonts/times.ttf",
            "C:/Windows/Fonts/timesbd.ttf",
            "C:/Windows/Fonts/timesi.ttf",
            "C:/Windows/Fonts/timesbi.ttf",
        ),
        # macOS system fonts
        (
            "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
            "/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf",
            "/System/Library/Fonts/Supplemental/Times New Roman Italic.ttf",
            "/System/Library/Fonts/Supplemental/Times New Roman Bold Italic.ttf",
        ),
        (
            "/Library/Fonts/Times New Roman.ttf",
            "/Library/Fonts/Times New Roman Bold.ttf",
            "/Library/Fonts/Times New Roman Italic.ttf",
            "/Library/Fonts/Times New Roman Bold Italic.ttf",
        ),
        # Liberation Serif (Standard drop-in metric replacement for Times New Roman on Linux)
        (
            "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSerif-BoldItalic.ttf",
        ),
        # DejaVu Serif
        (
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-BoldItalic.ttf",
        ),
        # FreeSerif
        (
            "/usr/share/fonts/truetype/freefont/FreeSerif.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSerifBold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSerifItalic.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSerifBoldItalic.ttf",
        ),
    ]

    for reg, bold, italic, bold_italic in font_candidates:
        if (
            Path(reg).is_file()
            and Path(bold).is_file()
            and Path(italic).is_file()
            and Path(bold_italic).is_file()
        ):
            try:
                pdfmetrics.registerFont(TTFont("AcademicSerif", reg))
                pdfmetrics.registerFont(TTFont("AcademicSerif-Bold", bold))
                pdfmetrics.registerFont(TTFont("AcademicSerif-Italic", italic))
                pdfmetrics.registerFont(TTFont("AcademicSerif-BoldItalic", bold_italic))
                registerFontFamily(
                    "AcademicSerif",
                    normal="AcademicSerif",
                    bold="AcademicSerif-Bold",
                    italic="AcademicSerif-Italic",
                    boldItalic="AcademicSerif-BoldItalic",
                )
                _REGISTERED_PDF_FONT = "AcademicSerif"
                return "AcademicSerif"
            except Exception as exc:
                logger.debug("Font registration failed for %s candidate, trying next: %s", reg, exc)
                continue

    _REGISTERED_PDF_FONT = "Times-Roman"
    return "Times-Roman"


_INLINE_MATH_CACHE: dict[tuple[str, str], str] = {}
_INLINE_MATH_DIR: tempfile.TemporaryDirectory[str] | None = None


def _sanitize_mathtext_str(clean: str) -> str:
    """Preprocess LaTeX math string for Matplotlib mathtext compatibility."""
    s = clean.strip()
    s = re.sub(r"\\ge\b", r"\\geq", s)
    s = re.sub(r"\\le\b", r"\\leq", s)
    s = re.sub(r"\\ne\b", r"\\neq", s)
    s = re.sub(r"\\qquad\b", r"\\;\\;", s)
    s = re.sub(r"\\quad\b", r"\\;", s)
    s = re.sub(r"\\text\{([^}]+)\}", r"\\rm{\1}", s)
    s = s.replace(r"\text", r"\rm").replace(r"\parallel", r"\Vert")
    s = re.sub(r"\\begin\{(?:align|aligned|gather|split|multline)\*?\}", "", s)
    s = re.sub(r"\\end\{(?:align|aligned|gather|split|multline)\*?\}", "", s)
    s = re.sub(r"&=", "=", s)
    s = re.sub(r"&", " ", s)
    return s.strip()


def _get_inline_math_img_tag(latex: str, math_fontset: str = "stix") -> str:
    global _INLINE_MATH_DIR
    clean = latex.strip()
    if clean.startswith("$") and clean.endswith("$") and len(clean) > 2:
        clean = clean[1:-1].strip()
    elif clean.startswith(r"\(") and clean.endswith(r"\)") and len(clean) > 4:
        clean = clean[2:-2].strip()

    cache_key = (math_fontset, clean)
    if cache_key in _INLINE_MATH_CACHE:
        return _INLINE_MATH_CACHE[cache_key]

    if _INLINE_MATH_DIR is None:
        _INLINE_MATH_DIR = tempfile.TemporaryDirectory(prefix="resbud_inline_math_")

    try:
        mathtext_str = _sanitize_mathtext_str(clean)
        if not (mathtext_str.startswith("$") and mathtext_str.endswith("$")):
            mathtext_str = f"${mathtext_str}$"

        rc: dict[Any, Any] = {"mathtext.fontset": math_fontset}
        if math_fontset == "cm":
            rc["font.family"] = "serif"
        with plt.rc_context(rc):
            fig = plt.figure()
            fig.patch.set_alpha(0.0)
            fig.text(0.5, 0.5, mathtext_str, fontsize=10, ha="center", va="center")
            buf = io.BytesIO()
            fig.savefig(
                buf, format="png", dpi=300, transparent=True, bbox_inches="tight", pad_inches=0.01
            )
            plt.close(fig)
        buf.seek(0)
        with PILImage.open(buf) as pil_img:
            w_px, h_px = pil_img.size
            w_pt = (w_px / 300.0) * 72.0
            h_pt = (h_px / 300.0) * 72.0
            max_w = 460.0
            if w_pt > max_w:
                scale = max_w / w_pt
                w_pt = max_w
                h_pt = h_pt * scale

            max_h = 13.5
            if h_pt > max_h:
                scale = max_h / h_pt
                h_pt = max_h
                w_pt = w_pt * scale

        file_path = os.path.join(
            _INLINE_MATH_DIR.name, f"math_{math_fontset}_{abs(hash(clean))}.png"
        )
        with open(file_path, "wb") as f:
            f.write(buf.getvalue())

        valign = -2
        tag = f'<img src="{file_path}" width="{w_pt:.1f}" height="{h_pt:.1f}" valign="{valign}"/>'
        _INLINE_MATH_CACHE[cache_key] = tag
        return tag
    except Exception:
        fallback = f"<i>{html.escape(clean)}</i>"
        _INLINE_MATH_CACHE[cache_key] = fallback
        return fallback


def _render_math_to_pdf_flowable(
    latex: str,
    styles: dict[str, ParagraphStyle],
    status: Literal["ok", "warning", "error"] = "ok",
    error_msg: str | None = None,
    max_width: float = 460.0,
    equation_number: str | None = None,
    math_fontset: str = "stix",
) -> Any:
    """Render a LaTeX display equation into a centered high-DPI image flowable or table."""
    clean = latex.strip()
    if clean.startswith("$$") and clean.endswith("$$") and len(clean) > 4:
        clean = clean[2:-2].strip()
    elif clean.startswith(r"\[") and clean.endswith(r"\]") and len(clean) > 4:
        clean = clean[2:-2].strip()
    elif clean.startswith(r"\(") and clean.endswith(r"\)") and len(clean) > 4:
        clean = clean[2:-2].strip()
    elif clean.startswith("$") and clean.endswith("$") and len(clean) > 2:
        clean = clean[1:-1].strip()

    available_math_w = max_width - 36.0 if equation_number else max_width

    if status in ("warning", "error"):
        warn_text = (
            f'<font color="#CC0000"><b>[Warning: Unsupported mathematical syntax]</b></font> '
            f"<i>{html.escape(clean)}</i>"
        )
        inner_flowable: Any = Paragraph(warn_text, styles["MathBlock"])
    else:
        # If it's a matrix environment like \begin{pmatrix} ... \end{pmatrix}
        m = re.search(r"\\begin\{(pmatrix|matrix|bmatrix)\}([\s\S]*?)\\end\{\1\}", clean)
        if m:
            body = m.group(2).strip()
            raw_rows = [r.strip() for r in body.split(r"\\") if r.strip()]
            if raw_rows:
                table_data = []
                matrix_cell_style = styles.get("TableCell", styles.get("Body"))
                for row in raw_rows:
                    row_cells = []
                    for cell in row.split("&"):
                        cell_text = cell.strip()
                        row_cells.append(
                            Paragraph(f"<i>{html.escape(cell_text)}</i>", matrix_cell_style)
                        )
                    table_data.append(row_cells)
                t_matrix = Table(table_data, hAlign="CENTER")
                t_matrix.setStyle(
                    TableStyle(
                        [
                            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                            ("LEFTPADDING", (0, 0), (-1, -1), 8),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                            ("TOPPADDING", (0, 0), (-1, -1), 4),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                        ]
                    )
                )
                inner_flowable = t_matrix
            else:
                inner_flowable = Paragraph(f"<i>{html.escape(clean)}</i>", styles["MathBlock"])
        else:
            # Render single-line or multiline aligned equations as stacked crisp images
            sanitized_full = _sanitize_mathtext_str(clean)
            eq_lines = [ln.strip() for ln in re.split(r"\\\\", sanitized_full) if ln.strip()]
            if not eq_lines:
                eq_lines = [sanitized_full]

            def _render_mathtext_img(line_tex: str) -> RLImage:
                m_str = line_tex
                if not (m_str.startswith("$") and m_str.endswith("$")):
                    m_str = f"${m_str}$"
                rc_disp: dict[Any, Any] = {"mathtext.fontset": math_fontset}
                if math_fontset == "cm":
                    rc_disp["font.family"] = "serif"
                with plt.rc_context(rc_disp):
                    fig = plt.figure()
                    fig.patch.set_alpha(0.0)
                    fig.text(
                        0.5,
                        0.5,
                        m_str,
                        fontsize=10.5 if math_fontset == "cm" else 12,
                        ha="center",
                        va="center",
                    )
                    buf = io.BytesIO()
                    fig.savefig(
                        buf,
                        format="png",
                        dpi=300,
                        transparent=True,
                        bbox_inches="tight",
                        pad_inches=0.03,
                    )
                    plt.close(fig)
                buf.seek(0)
                with PILImage.open(buf) as pil_img:
                    w_px, h_px = pil_img.size
                    w_pt = (w_px / 300.0) * 72.0
                    h_pt = (h_px / 300.0) * 72.0
                    if w_pt > available_math_w:
                        scale = available_math_w / w_pt
                        w_pt = available_math_w
                        h_pt = h_pt * scale
                buf.seek(0)
                img = RLImage(buf, width=w_pt, height=h_pt)
                img.hAlign = "CENTER"
                return img

            try:
                if len(eq_lines) == 1:
                    inner_flowable = _render_mathtext_img(eq_lines[0])
                else:
                    line_rows = [[_render_mathtext_img(ln)] for ln in eq_lines]
                    t_lines = Table(line_rows, hAlign="CENTER")
                    t_lines.setStyle(
                        TableStyle(
                            [
                                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                ("TOPPADDING", (0, 0), (-1, -1), 1),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                            ]
                        )
                    )
                    inner_flowable = t_lines
            except Exception:
                warn_text = (
                    f'<font color="#CC0000"><b>[Warning: Unsupported mathematical syntax]</b></font> '
                    f"<i>{html.escape(clean)}</i>"
                )
                inner_flowable = Paragraph(warn_text, styles["MathBlock"])

    if equation_number:
        clean_num = equation_number.strip("()")
        base_style = styles.get("Body") or styles.get("MathBlock") or next(iter(styles.values()))
        num_style = ParagraphStyle(
            "EqNumRight",
            parent=base_style,
            fontName=base_style.fontName,
            fontSize=10.0 if math_fontset == "cm" else 9.5,
            alignment=2,  # Right-aligned
        )
        num_p = Paragraph(f"({clean_num})", num_style)
        t_eq = Table([[inner_flowable, num_p]], colWidths=[max_width - 36.0, 36.0], hAlign="CENTER")
        t_eq.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("ALIGN", (0, 0), (0, 0), "CENTER"),
                    ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("TOPPADDING", (0, 0), (-1, -1), 2),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ]
            )
        )
        return t_eq

    return inner_flowable


def spans_to_reportlab_html(
    spans: list[InlineSpan],
    math_fontset: str = "stix",
    footnote_ids_out: list[str] | None = None,
) -> str:
    """Convert typed inline spans to safe ReportLab XML/HTML markup."""
    parts: list[str] = []
    for span in spans:
        escaped = html.escape(span.content)
        if span.kind == "math":
            parts.append(_get_inline_math_img_tag(span.content, math_fontset=math_fontset))
        elif span.kind == "footnote_ref":
            if footnote_ids_out is not None:
                footnote_ids_out.append(span.content)
            parts.append(f"<sup>{escaped}</sup>")
        elif span.kind == "code":
            parts.append(f"<font face='Courier' size='8.5'>{escaped}</font>")
        elif span.kind == "bold":
            parts.append(f"<b>{escaped}</b>")
        elif span.kind == "italic":
            parts.append(f"<i>{escaped}</i>")
        elif span.kind == "bold_italic":
            parts.append(f"<b><i>{escaped}</i></b>")
        elif span.kind == "link":
            parts.append(f"<u>{escaped}</u>")
        else:
            parts.append(escaped)
    return "".join(parts)


def render_blocks_to_pdf(
    story: list[Any],
    blocks: list[MarkdownBlock],
    styles: dict[str, ParagraphStyle],
    section_index: int,
    numbered: bool = True,
    max_width: float = 460.0,
    two_column: bool = False,
    figure_lookup: dict[str, Any] | None = None,
    equation_counter: int = 1,
    template_id: str = "default",
    figure_counter: list[int] | None = None,
    table_counter: list[int] | None = None,
    full_width_figure_handler: Any | None = None,
    full_width_table_handler: Any | None = None,
) -> int:
    """Render structured Markdown blocks into a ReportLab PDF story with hierarchical numbering."""
    sub_index = 0
    subsub_index = 0
    is_ieeetran = template_id == IEEETRAN_TEMPLATE_ID
    math_fontset = "cm" if is_ieeetran else "stix"

    idx = 0
    n_blocks = len(blocks)
    while idx < n_blocks:
        block = blocks[idx]
        if isinstance(block, HeadingBlock):
            if block.level == 2:
                sub_index += 1
                subsub_index = 0
                if is_ieeetran:
                    title_text = (
                        format_ieeetran_heading_2(sub_index, block.title)
                        if numbered
                        else block.title
                    )
                else:
                    title_text = (
                        f"{section_index}.{sub_index} {block.title}" if numbered else block.title
                    )
                story.append(Paragraph(html.escape(title_text), styles["Heading2"]))
            else:
                subsub_index += 1
                if is_ieeetran:
                    title_text = (
                        format_ieeetran_heading_3(subsub_index, block.title)
                        if numbered
                        else f"{block.title.rstrip(':')}:"
                    )
                    if idx + 1 < n_blocks and isinstance(blocks[idx + 1], ParagraphBlock):
                        next_para = blocks[idx + 1]
                        assert isinstance(next_para, ParagraphBlock)
                        fn_ids: list[str] = []
                        body_html = spans_to_reportlab_html(
                            next_para.spans,
                            math_fontset=math_fontset,
                            footnote_ids_out=fn_ids,
                        )
                        merged_html = f"<i>{html.escape(title_text)}</i> {body_html}"
                        p_style = styles.get("BodyRunIn", styles["Body"])
                        p_flow = Paragraph(merged_html, p_style)
                        if fn_ids:
                            p_flow._resbud_footnote_ids = fn_ids
                        story.append(p_flow)
                        idx += 2
                        continue
                    story.append(Paragraph(f"<i>{html.escape(title_text)}</i>", styles["Heading3"]))
                else:
                    title_text = (
                        f"{section_index}.{sub_index}.{subsub_index} {block.title}"
                        if numbered
                        else block.title
                    )
                    story.append(Paragraph(html.escape(title_text), styles["Heading3"]))

        elif isinstance(block, ParagraphBlock):
            plain_text = "".join(span.content for span in block.spans).strip()
            is_table_caption = bool(
                re.match(r"^(?:TABLE|Table)\s+[IVXLCDM0-9]+[\s.:\-–—]", plain_text)
            )
            fn_ids = []
            if is_table_caption and is_ieeetran:
                if table_counter is not None:
                    table_counter[0] += 1
                    t_num = table_counter[0]
                else:
                    t_num = 1
                prefix, title_part = format_ieeetran_table_caption(t_num, plain_text)
                formatted_cap = f"{prefix} {title_part}" if title_part else prefix
                cap_key = (
                    "TableCaptionCenter"
                    if (len(formatted_cap) <= 50 and "TableCaptionCenter" in styles)
                    else "TableCaption"
                )
                cap_style = styles.get(cap_key, styles["Body"])
                cap_p = Paragraph(html.escape(formatted_cap), cap_style)
                story.append(cap_p)
                idx += 1
                continue

            if is_ieeetran:
                pub_split = _split_publication_statement(plain_text)
                if pub_split is not None and not any(
                    s.kind in ("bold", "bold_italic", "math") for s in block.spans
                ):
                    pub_label, pub_rest = pub_split
                    pub_spans = [InlineSpan(kind="bold", content=pub_label)]
                    if pub_rest:
                        pub_spans.append(InlineSpan(kind="text", content=f" {pub_rest}"))
                    html_text = spans_to_reportlab_html(
                        pub_spans, math_fontset=math_fontset, footnote_ids_out=fn_ids
                    )
                    p_flow = Paragraph(html_text, styles["Body"])
                    if fn_ids:
                        p_flow._resbud_footnote_ids = fn_ids
                    story.append(p_flow)
                    idx += 1
                    continue

            html_text = spans_to_reportlab_html(
                block.spans, math_fontset=math_fontset, footnote_ids_out=fn_ids
            )
            if is_table_caption and "TableCaption" in styles:
                p_flow = Paragraph(html_text, styles["TableCaption"])
                story.append(p_flow)
            elif is_table_caption:
                cap_parent = styles.get("Body") or next(iter(styles.values()))
                cap_style = ParagraphStyle(
                    "InlineTableCap",
                    parent=cap_parent,
                    alignment=1,
                    spaceBefore=6,
                    spaceAfter=2,
                    keepWithNext=True,
                )
                story.append(Paragraph(html_text, cap_style))
            else:
                p_flow = Paragraph(html_text, styles["Body"])
                if fn_ids:
                    p_flow._resbud_footnote_ids = fn_ids
                story.append(p_flow)

        elif isinstance(block, ListBlock):
            for item_idx, item_spans in enumerate(block.items, start=block.start_num):
                fn_ids = []
                item_html = spans_to_reportlab_html(
                    item_spans, math_fontset=math_fontset, footnote_ids_out=fn_ids
                )
                prefix = f"{item_idx}. " if block.ordered else "• "
                p_flow = Paragraph(f"{prefix}{item_html}", styles["ListItem"])
                if fn_ids:
                    p_flow._resbud_footnote_ids = fn_ids
                story.append(p_flow)

        elif isinstance(block, BlockquoteBlock):
            html_text = spans_to_reportlab_html(block.spans, math_fontset=math_fontset)
            story.append(Paragraph(f"<i>{html_text}</i>", styles["Blockquote"]))

        elif isinstance(block, CodeBlock):
            story.append(Preformatted(block.code, styles["CodeBlock"]))

        elif isinstance(block, (MathBlock, EquationBlockNode)):
            assigned_eq_num = block.equation_id
            if not assigned_eq_num:
                assigned_eq_num = str(equation_counter)
                equation_counter += 1
            elif assigned_eq_num.isdigit():
                equation_counter = max(equation_counter, int(assigned_eq_num) + 1)

            flowable = _render_math_to_pdf_flowable(
                block.latex,
                styles,
                status=block.rendering_status,
                error_msg=block.validation_error,
                max_width=max_width,
                equation_number=assigned_eq_num,
                math_fontset=math_fontset,
            )
            story.append(Spacer(1, 3 if is_ieeetran else (2 if two_column else 4)))
            story.append(flowable)
            story.append(Spacer(1, 3 if is_ieeetran else (2 if two_column else 4)))

        elif isinstance(block, TableBlock):
            num_cols = max([len(block.headers)] + [len(r) for r in block.rows] + [1])
            if is_ieeetran and num_cols >= 6 and full_width_table_handler is not None:
                full_width_table_handler(block.headers, block.rows)
            else:
                _render_table_to_pdf(
                    story,
                    block.headers,
                    block.rows,
                    styles,
                    max_width=max_width,
                    booktabs=is_ieeetran,
                    math_fontset=math_fontset,
                )

        elif isinstance(block, FigureBlock):
            fig_obj = (figure_lookup or {}).get(block.src)
            if fig_obj is not None:
                is_full = getattr(fig_obj, "column_span", "column_width") == "full_width"
                img_src = getattr(fig_obj, "data_uri", None) or block.src
                caption_text = getattr(fig_obj, "caption", None) or block.caption
            else:
                is_full = "full_width" in block.src or "full_width" in block.caption.lower()
                img_src = block.src
                caption_text = block.caption

            if is_ieeetran:
                if figure_counter is not None:
                    figure_counter[0] += 1
                    f_num = figure_counter[0]
                else:
                    f_num = 1
                if not re.match(r"^Fig\.\s*\d+:", caption_text.strip()):
                    caption_text = format_ieeetran_figure_caption(f_num, caption_text)

            if is_ieeetran and is_full and full_width_figure_handler is not None:
                full_width_figure_handler(img_src, caption_text)
            else:
                effective_w = 460.0 if (is_full and not two_column) else max_width
                _render_figure_src_to_pdf(
                    story,
                    img_src,
                    caption_text,
                    styles,
                    max_width=effective_w,
                    figure_lookup=figure_lookup,
                    ieeetran_caption=is_ieeetran,
                    math_fontset=math_fontset,
                )

        elif isinstance(block, ChartBlock):
            is_full_chart = (
                "panels" in block.spec.lower() or "full_width: true" in block.spec.lower()
            )
            chart_bytes = render_academic_chart_from_spec(block.spec, full_width=is_full_chart)
            if chart_bytes:
                caption = "Figure: Quantitative Results"
                for c_line in block.spec.split("\n"):
                    if c_line.strip().lower().startswith("title:"):
                        caption = f"Figure: {c_line.split(':', 1)[1].strip()}"
                        break
                if is_ieeetran:
                    if figure_counter is not None:
                        figure_counter[0] += 1
                        f_num = figure_counter[0]
                    else:
                        f_num = 1
                    caption = format_ieeetran_figure_caption(f_num, caption)
                if is_ieeetran and is_full_chart and full_width_figure_handler is not None:
                    b64_uri = "data:image/png;base64," + base64.b64encode(chart_bytes).decode(
                        "ascii"
                    )
                    full_width_figure_handler(b64_uri, caption)
                else:
                    effective_w = 460.0 if (is_full_chart and not two_column) else max_width
                    _render_figure_bytes_to_pdf(
                        story,
                        chart_bytes,
                        caption,
                        styles,
                        max_width=effective_w,
                        ieeetran_caption=is_ieeetran,
                        math_fontset=math_fontset,
                    )
        idx += 1

    return equation_counter


def _render_table_to_pdf(
    story: list[Any],
    headers: list[str],
    rows: list[list[str]],
    styles: dict[str, ParagraphStyle],
    max_width: float = 460.0,
    booktabs: bool = False,
    math_fontset: str = "stix",
) -> None:
    try:
        all_rows = [headers] + rows
        num_cols = max(len(r) for r in all_rows)
        col_widths = _compute_proportional_col_widths(all_rows, num_cols, max_width)
        base_cell_style = styles["TableCell"]
        if booktabs:
            col_is_numeric: list[bool] = []
            for c_idx in range(num_cols):
                data_vals = [r[c_idx].strip() for r in rows if c_idx < len(r) and r[c_idx].strip()]
                col_is_numeric.append(
                    bool(data_vals)
                    and c_idx > 0
                    and sum(1 for v in data_vals if _is_numeric_table_cell(v))
                    >= max(1, len(data_vals) // 2 + 1)
                )
            left_style = ParagraphStyle("BooktabsLeft", parent=base_cell_style, alignment=0)
            right_style = ParagraphStyle("BooktabsRight", parent=base_cell_style, alignment=2)
            data = []
            for row in all_rows:
                row_cells = []
                for c_idx, cell in enumerate(row):
                    c_style = (
                        right_style
                        if (c_idx < len(col_is_numeric) and col_is_numeric[c_idx])
                        else left_style
                    )
                    cell_html = spans_to_reportlab_html(
                        parse_inline_spans(cell.strip()), math_fontset=math_fontset
                    )
                    row_cells.append(Paragraph(cell_html, c_style))
                data.append(row_cells)
            t = Table(data, colWidths=col_widths, hAlign="CENTER")
            t.setStyle(
                TableStyle(
                    [
                        ("LINEABOVE", (0, 0), (-1, 0), 0.8, colors.black),
                        ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black),
                        ("LINEBELOW", (0, -1), (-1, -1), 0.8, colors.black),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 3),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                        ("TOPPADDING", (0, 0), (-1, 0), 3),
                        ("BOTTOMPADDING", (0, 0), (-1, 0), 3),
                        ("TOPPADDING", (0, 1), (-1, -1), 1.5),
                        ("BOTTOMPADDING", (0, 1), (-1, -1), 1.5),
                    ]
                )
            )
            story.append(Spacer(1, 3))
            story.append(t)
            story.append(Spacer(1, 6))
            return

        cell_style = (
            ParagraphStyle(
                "CompactTableCell",
                parent=base_cell_style,
                fontSize=max(6.8, base_cell_style.fontSize - 1.0),
                leading=max(8.5, base_cell_style.leading - 1.0),
            )
            if (max_width < 300.0 and num_cols >= 5)
            else base_cell_style
        )
        data = [
            [
                Paragraph(
                    f"<b>{html.escape(cell)}</b>" if r_idx == 0 else html.escape(cell),
                    cell_style,
                )
                for cell in row
            ]
            for r_idx, row in enumerate(all_rows)
        ]
        t = Table(data, colWidths=col_widths, hAlign="CENTER")
        t.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F0F0F0")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 3),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        story.append(Spacer(1, 4))
        story.append(t)
        story.append(Spacer(1, 6))
    except Exception as exc:
        logger.warning("Failed to render table to PDF: %s", exc)


def _render_figure_bytes_to_pdf(
    story: list[Any],
    img_bytes: bytes,
    caption: str,
    styles: dict[str, ParagraphStyle],
    max_width: float = 420.0,
    ieeetran_caption: bool = False,
    math_fontset: str = "stix",
) -> None:
    max_h = 400.0 if max_width > 300.0 else 320.0
    processed = process_image_for_document(img_bytes, max_width_pt=max_width, max_height_pt=max_h)
    if processed is not None:
        buf, target_w, target_h = processed
        rl_img = RLImage(buf, width=target_w, height=target_h)
        rl_img.hAlign = "CENTER"
        if ieeetran_caption:
            cap_key = (
                "CaptionCenter"
                if (len(caption.strip()) <= 50 and "CaptionCenter" in styles)
                else "Caption"
            )
            cap_html = spans_to_reportlab_html(
                parse_inline_spans(caption), math_fontset=math_fontset
            )
            caption_p = Paragraph(cap_html, styles[cap_key])
        else:
            caption_p = Paragraph(html.escape(caption), styles["Caption"])
        story.append(KeepTogether([Spacer(1, 4), rl_img, Spacer(1, 3), caption_p, Spacer(1, 6)]))
    else:
        logger.warning("Rendering placeholder for unprocessable figure bytes: %s", caption)
        placeholder_text = caption if caption.lower().startswith("figure") else f"Figure: {caption}"
        placeholder = Paragraph(f"<i>[{html.escape(placeholder_text)}]</i>", styles["Caption"])
        story.append(KeepTogether([Spacer(1, 4), placeholder, Spacer(1, 6)]))


def _render_figure_src_to_pdf(
    story: list[Any],
    img_src: str,
    caption: str,
    styles: dict[str, ParagraphStyle],
    max_width: float = 420.0,
    figure_lookup: dict[str, Any] | None = None,
    ieeetran_caption: bool = False,
    math_fontset: str = "stix",
) -> None:
    img_bytes = decode_image_source(img_src)
    if img_bytes is None and figure_lookup and img_src in figure_lookup:
        fig_obj = figure_lookup[img_src]
        img_bytes = decode_image_source(getattr(fig_obj, "data_uri", "") or "")

    if img_bytes is not None:
        _render_figure_bytes_to_pdf(
            story,
            img_bytes,
            caption,
            styles,
            max_width=max_width,
            ieeetran_caption=ieeetran_caption,
            math_fontset=math_fontset,
        )
    else:
        logger.warning("Rendering placeholder for unprocessable figure source: %s", caption)
        placeholder_text = caption if caption.lower().startswith("figure") else f"Figure: {caption}"
        placeholder = Paragraph(f"<i>[{html.escape(placeholder_text)}]</i>", styles["Caption"])
        story.append(KeepTogether([Spacer(1, 4), placeholder, Spacer(1, 6)]))
