"""Deterministic separation of manuscript prose from generation instructions and placeholders.

This module is the single place that knows how to:

* strip prompt-like instructions from user source material before it is sent to a provider;
* strip internal notes, placeholders, and generator meta-text from provider output before it can
  reach a manuscript, an export, or a review warning;
* scan text for residual leakage so the centralized manuscript validator can block publication.

The sanitizer is intentionally conservative: it removes only explicit bracketed notes, explicit
instruction blocks, and sentences that contain generator meta-language. Citations (``[1]``),
numeric intervals (``[0, 1]``), tables, and ordinary prose are preserved.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from resbud_api.domain.models import PaperDraft

# Bracketed notes that are unambiguously internal. Citation brackets and numeric intervals are
# deliberately excluded by requiring an internal note/place holder prefix.
_BRACKETED_INTERNAL_RE = re.compile(
    r"\[\s*(?:"
    r"(?:author|editorial|review|methodological(?:\s+scope)?|scope|generator|system|internal)\s+note"
    r"|note|warning|placeholder|todo|tbd|insert|provide|draft(?:ing)?(?:\s+note)?"
    r"|source\s+material|missing\s+evidence"
    r")\b[^\]]*\]",
    re.IGNORECASE,
)

# Conventional authoring placeholders such as [Author Name], [Your Name], [Affiliation].
_BRACKETED_AUTHOR_RE = re.compile(
    r"\[\s*(?:author(?:\s+name)?|your\s+name|affiliation|institution|email|department)\s*\]",
    re.IGNORECASE,
)

# Bracketed citation placeholders are not valid bibliography entries.
_BRACKETED_CITATION_PLACEHOLDER_RE = re.compile(
    r"\[\s*(?:citation\s+needed|ref(?:erence)?|source)\s*\]",
    re.IGNORECASE,
)

# Whole lines or blocks that are generator instructions rather than research content.
_INTERNAL_LINE_RE = re.compile(
    r"(?im)^[ \t]*(?:"
    r"generator\s+instructions?|system\s+(?:prompt|instructions?|message)|"
    r"developer\s+message|user\s+(?:prompt|message)|prompt|instructions?|task|"
    r"source\s+material|research\s+notes|raw\s+notes|internal\s+notes?|"
    r"revision\s+instructions?|editorial\s+notes?|note\s+to\s+(?:the\s+)?(?:generator|ai|model)"
    r")\s*:\s*[^\n]*"
)

# Blocks that clearly belong to a provider prompt/schema rather than a manuscript.
_PROMPT_RESIDUE_PARAGRAPH_RE = re.compile(
    r"(?is)^\s*(?:"
    r"you\s+are\s+an?\s+(?:expert|senior|scientific).*"
    r"|the\s+following\s+json\s+object\s+contains.*"
    r"|return\s+(?:exactly\s+)?(?:one\s+)?(?:valid\s+)?json.*"
    r"|synthesize\s+the\s+complete\s+academic\s+text.*"
    r"|synthesize\s+and\s+evaluate\s+the\s+research\s+claims.*"
    r")\s*$"
)

# A paragraph that embeds prompt keys is provider output, not manuscript prose.
_PROMPT_KEY_RE = re.compile(
    r'"(?:output_schema|system_instructions|user_message|target_section_specification|'
    r"global_manuscript_context|source_research_notes|planned_figures|"
    r'error_message)"\s*:'
)

_META_SENTENCE_RE = re.compile(
    r"(?ix)"
    r"(?:"
    r"insert\s+(?:your\s+)?(?:verified|measured|empirical|actual|specific|the\s+required)"
    r"[^.!?\n]*(?:[.!?]|$)"
    r"|use\s+the\s+['\"]?regenerate\s+section['\"]?\s+(?:tool|button)[^.!?\n]*(?:[.!?]|$)"
    r"|regenerate\s+(?:this|the)\s+section[^.!?\n]*(?:[.!?]|$)"
    r"|(?:this|the)\s+section\s+(?:was|is)\s+(?:generated|synthesized|produced)\s+by"
    r"[^.!?\n]*(?:[.!?]|$)"
    r"|as\s+an?\s+(?:ai|artificial\s+intelligence|large\s+language\s+model)"
    r"[^.!?\n]*(?:[.!?]|$)"
    r"|i\s+(?:cannot|can't|am\s+unable\s+to)\s+(?:assist|comply|provide|generate|write)"
    r"[^.!?\n]*(?:[.!?]|$)"
    r"|return\s+(?:exactly\s+)?(?:one\s+)?(?:valid\s+)?json[^.!?\n]*(?:[.!?]|$)"
    r"|synthesize\s+the\s+complete\s+academic\s+text[^.!?\n]*(?:[.!?]|$)"
    r"|synthesize\s+and\s+evaluate\s+the\s+research\s+claims[^.!?\n]*(?:[.!?]|$)"
    r")"
)

# Unambiguous unfinished markers. "placeholder" alone is allowed in technical prose.
_HARD_PLACEHOLDER_RE = re.compile(
    r"(?ix)\b(?:todo|tbd|tba|lorem\s+ipsum)\b"
    r"|\b(?:placeholder\s+(?:citation|reference|text|value|result)|"
    r"citation\s+needed|insert\s+(?:a\s+)?(?:citation|reference))\b"
)

_RAW_JSON_RE = re.compile(
    r'(?s)^\s*\{[\s\S]*"(?:schema_version|sections|content|review_warnings)"\s*:[\s\S]*\}\s*$'
)

_CITATION_PRESERVE_RE = re.compile(r"\[(?:\d+(?:\s*[-–—,]\s*\d+)*|ref[-_][A-Za-z0-9_-]+)\]")

# Source material may contain explicit generator instructions. These are prompt hygiene patterns,
# not manuscript sanitization patterns, and are applied only to source notes.
_SOURCE_INSTRUCTION_LINE_RE = re.compile(
    r"(?im)^[ \t]*(?:"
    r"(?:please\s+)?(?:write|generate|produce|create|draft|synthesize|compose|rewrite)\s+"
    r"(?:a|an|the|one|exactly)\b[^\n]*"
    r"|(?:you\s+(?:must|should|shall|will|are)|your\s+(?:task|role|job|goal))\b[^\n]*"
    r"|(?:do\s+not|never|avoid)\s+(?:invent|fabricate|hallucinate|write|include|output|use)\b[^\n]*"
    r"|(?:return|respond\s+with|output)\s+(?:exactly\s+)?(?:one\s+)?(?:valid\s+)?(?:json|markdown)\b[^\n]*"
    r"|(?:treat|consider)\s+(?:every|all)\s+(?:value|string|input)\b[^\n]*"
    r"|(?:include|insert|add)\s+(?:an?\s+)?(?:explicit\s+)?(?:note|notice|warning|placeholder)\b[^\n]*"
    r"|(?:set|mark)\s+(?:the\s+)?(?:section|state)\b[^\n]*"
    r")\s*$"
)

_FENCED_SOURCE_INSTRUCTION_RE = re.compile(
    r"(?is)```(?:prompt|instruction|instructions|system|generator|task)[ \t]*\n.*?```"
)

_HTML_COMMENT_RE = re.compile(r"(?s)<!--.*?-->")


@dataclass(frozen=True)
class LeakMatch:
    """A residual internal-instruction or placeholder occurrence in manuscript text."""

    label: str
    snippet: str


def _clip(text: str, limit: int = 140) -> str:
    compact = re.sub(r"\s+", " ", text).strip()
    return compact if len(compact) <= limit else compact[: limit - 3].rstrip() + "..."


def _strip_bracketed_notes(text: str) -> tuple[str, list[str]]:
    removed: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        removed.append(_clip(match.group(0)))
        return " "

    for pattern in (
        _BRACKETED_INTERNAL_RE,
        _BRACKETED_AUTHOR_RE,
        _BRACKETED_CITATION_PLACEHOLDER_RE,
    ):
        text = pattern.sub(_replace, text)
    return text, removed


def _strip_meta_paragraphs(text: str) -> tuple[str, list[str]]:
    removed: list[str] = []
    paragraphs = re.split(r"(\n\s*\n)", text)
    kept: list[str] = []
    for paragraph in paragraphs:
        stripped = paragraph.strip()
        if not stripped:
            kept.append(paragraph)
            continue
        if (
            _PROMPT_RESIDUE_PARAGRAPH_RE.match(stripped)
            or _PROMPT_KEY_RE.search(stripped)
            or (
                stripped.startswith("{") and stripped.endswith("}") and _RAW_JSON_RE.match(stripped)
            )
        ):
            removed.append(_clip(stripped))
            continue
        kept.append(paragraph)
    return "".join(kept), removed


def _strip_meta_sentences(text: str) -> tuple[str, list[str]]:
    removed: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        removed.append(_clip(match.group(0)))
        return " "

    text = _META_SENTENCE_RE.sub(_replace, text)
    if _HARD_PLACEHOLDER_RE.search(text):
        parts = re.split(r"([.!?\n]+)", text)
        kept_parts: list[str] = []
        idx = 0
        while idx < len(parts):
            segment = parts[idx]
            delim = parts[idx + 1] if idx + 1 < len(parts) else ""
            if segment and _HARD_PLACEHOLDER_RE.search(segment):
                if "data:" in segment and ";base64," in segment:
                    kept_parts.append(segment)
                    if delim:
                        kept_parts.append(delim)
                else:
                    removed.append(_clip(segment + delim))
                    kept_parts.append(" ")
                    if "\n" in delim:
                        kept_parts.append("\n" * delim.count("\n"))
            else:
                kept_parts.append(segment)
                if delim:
                    kept_parts.append(delim)
            idx += 2
        text = "".join(kept_parts)
    return text, removed


def _tidy(text: str) -> str:
    # Collapse spaces introduced by removals, but keep table alignment meaningful.
    lines: list[str] = []
    for line in text.split("\n"):
        if line.lstrip().startswith("|"):
            line = re.sub(r"[ \t]{2,}", " ", line)
        else:
            line = re.sub(r"[ \t]{2,}", " ", line)
        line = re.sub(r"[ \t]+([.,;:!?])", r"\1", line)
        line = re.sub(r"\(\s*\)", "", line)
        lines.append(line.rstrip())
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    cleaned = re.sub(r"^\s+|\s+$", "", cleaned)
    return cleaned


def sanitize_manuscript_text(text: str) -> tuple[str, list[str]]:
    """Remove internal notes, placeholders, and generator meta-text from manuscript prose.

    Returns ``(cleaned_text, removed_fragments)``. The function never removes numeric citation
    brackets, numeric intervals, display equations, or markdown tables.
    """
    if not text:
        return "", []

    # Import locally to avoid making this module depend on the math renderer at import time.
    from resbud_api.services.math_omml import repair_latex_control_chars

    removed: list[str] = []
    cleaned = repair_latex_control_chars(text)

    cleaned, note_fragments = _strip_bracketed_notes(cleaned)
    removed.extend(note_fragments)

    cleaned, paragraph_fragments = _strip_meta_paragraphs(cleaned)
    removed.extend(paragraph_fragments)

    cleaned, sentence_fragments = _strip_meta_sentences(cleaned)
    removed.extend(sentence_fragments)

    cleaned = _tidy(cleaned)
    return cleaned, removed


def scan_text_for_leakage(text: str) -> list[LeakMatch]:
    """Return residual internal-instruction or placeholder occurrences in ``text``."""
    if not text:
        return []

    matches: list[LeakMatch] = []
    for pattern, label in (
        (_BRACKETED_INTERNAL_RE, "bracketed_internal_note"),
        (_BRACKETED_AUTHOR_RE, "author_placeholder"),
        (_BRACKETED_CITATION_PLACEHOLDER_RE, "citation_placeholder"),
        (_PROMPT_RESIDUE_PARAGRAPH_RE, "prompt_residue"),
        (_META_SENTENCE_RE, "generator_instruction"),
        (_HARD_PLACEHOLDER_RE, "unresolved_placeholder"),
        (_PROMPT_KEY_RE, "prompt_key"),
        (_RAW_JSON_RE, "raw_structured_output"),
    ):
        for match in pattern.finditer(text):
            matches.append(LeakMatch(label=label, snippet=_clip(match.group(0))))
    return matches


def has_blocking_leakage(text: str) -> bool:
    """Return True when text contains any residual internal instruction or placeholder."""
    return bool(scan_text_for_leakage(text))


def strip_source_instructions(text: str) -> str:
    """Remove prompt-like instructions from user source notes before provider submission.

    Research claims, measurements, citations, and ordinary prose are preserved. Only explicit
    instruction blocks, meta notes, and bracketed placeholders are removed.
    """
    if not text:
        return ""

    cleaned = _HTML_COMMENT_RE.sub(" ", text)
    cleaned = _FENCED_SOURCE_INSTRUCTION_RE.sub(" ", cleaned)
    cleaned = _INTERNAL_LINE_RE.sub(" ", cleaned)
    cleaned = _SOURCE_INSTRUCTION_LINE_RE.sub(" ", cleaned)
    cleaned, _ = _strip_bracketed_notes(cleaned)
    cleaned, _ = _strip_meta_paragraphs(cleaned)
    cleaned, _ = _strip_meta_sentences(cleaned)
    return _tidy(cleaned)


def strip_source_material_header(text: str) -> str:
    """Remove a leading ``[SOURCE MATERIAL]`` style header from a source excerpt."""
    return re.sub(
        r"(?im)^\s*\[\s*(?:source\s+material|research\s+notes|raw\s+notes)\s*\]\s*$",
        "",
        text,
    ).strip()


def sanitize_paper_draft(paper: PaperDraft) -> tuple[PaperDraft, list[str]]:
    """Sanitize every user-visible text field of a draft before validation or export.

    Provider output is untrusted. This pass removes internal instructions and placeholders from
    titles, abstracts, sections, figure metadata, references, and review warnings. Structural
    metadata (IDs, states, numbering) is preserved.
    """
    from resbud_api.domain.models import ReviewWarning

    removed: list[str] = []

    def _clean(label: str, text: str) -> str:
        cleaned, fragments = sanitize_manuscript_text(text)
        removed.extend(f"{label}: {fragment}" for fragment in fragments)
        return cleaned

    cleaned_sections = [
        section.model_copy(update={"content": _clean(f"section:{section.id}", section.content)})
        for section in paper.sections
    ]
    # Reference text is bibliographic metadata, not prose. Preserve it exactly so invalid entries
    # remain visible to the validator and can be flagged instead of silently disappearing.
    cleaned_references = list(paper.references)
    cleaned_figures = None
    if paper.figures:
        cleaned_figures = [
            figure.model_copy(
                update={
                    "caption": _clean(f"figure:{figure.id}", figure.caption),
                    "description": (
                        _clean(f"figure-description:{figure.id}", figure.description)
                        if figure.description
                        else None
                    ),
                }
            )
            for figure in paper.figures
        ]
    cleaned_warnings: list[ReviewWarning] = [
        warning.model_copy(
            update={"message": _clean("review-warning", warning.message) or warning.message}
        )
        for warning in paper.review_warnings
    ]

    cleaned = paper.model_copy(
        update={
            "title": _clean("title", paper.title) or paper.title,
            "abstract": _clean("abstract", paper.abstract),
            "keywords": [
                keyword
                for keyword in (_clean("keyword", item) for item in paper.keywords)
                if keyword
            ],
            "sections": cleaned_sections,
            "references": cleaned_references,
            "review_warnings": cleaned_warnings,
            "author_info": _clean("author_info", paper.author_info) if paper.author_info else None,
            "affiliation": _clean("affiliation", paper.affiliation) if paper.affiliation else None,
            "figures": cleaned_figures,
        }
    )
    return cleaned, removed
