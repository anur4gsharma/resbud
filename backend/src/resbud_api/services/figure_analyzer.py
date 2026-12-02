"""Multimodal Figure Analysis Service: Categorization, duplicate detection, and section mapping."""

from __future__ import annotations

import hashlib
import io
import re
from typing import Any

from PIL import Image as PILImage

from resbud_api.domain.models import (
    FigureCategory,
    StructuredFigure,
)
from resbud_api.providers.base import ResearchBrief
from resbud_api.services.image_processor import decode_image_source

# Category detection keywords
CATEGORY_PATTERNS: list[tuple[FigureCategory, list[str]]] = [
    (
        "flowchart",
        [
            "flowchart",
            "workflow",
            "flow-chart",
            "pipeline",
            "sequence",
            "process_flow",
            "lifecycle",
            "state_machine",
        ],
    ),
    (
        "architecture_diagram",
        [
            "architecture",
            "framework",
            "block_diagram",
            "system_design",
            "overview_diagram",
            "module",
            "topology",
            "schematic",
            "network_diagram",
        ],
    ),
    (
        "screenshot",
        [
            "screenshot",
            "screen",
            "interface",
            "ui",
            "gui",
            "mobile_app",
            "web_app",
            "dashboard",
            "display",
        ],
    ),
    (
        "graph",
        [
            "graph",
            "plot",
            "curve",
            "distribution",
            "loss",
            "accuracy",
            "scatter",
            "histogram",
            "roc",
            "pr_curve",
            "confusion_matrix",
            "bar_chart",
        ],
    ),
    (
        "experimental_result",
        [
            "result",
            "benchmark",
            "performance",
            "comparison",
            "ablation",
            "speedup",
            "latency",
            "throughput",
            "metric",
            "empirical",
        ],
    ),
    (
        "photograph",
        [
            "photo",
            "photograph",
            "camera",
            "specimen",
            "apparatus",
            "microscopy",
            "hardware",
            "setup",
            "field",
        ],
    ),
    (
        "table_image",
        [
            "table",
            "tabular",
            "matrix",
            "summary_table",
        ],
    ),
]


def classify_figure_category(figure: StructuredFigure) -> FigureCategory:
    """Classify the figure category using filename, title, caption, and description keywords."""
    if figure.category and figure.category != "other":
        return figure.category

    combined_text = (
        f"{figure.filename} {figure.title or ''} {figure.caption} {figure.description or ''}"
    ).lower()

    for category, keywords in CATEGORY_PATTERNS:
        for kw in keywords:
            if re.search(r"\b" + re.escape(kw) + r"\b", combined_text) or kw in combined_text:
                return category

    return "other"


def infer_target_section(
    figure: StructuredFigure,
    available_sections: list[str],
) -> str | None:
    """Infer the most contextually relevant section for a figure based on its category and semantic metadata."""
    if figure.related_section and figure.related_section in available_sections:
        return figure.related_section

    combined_text = (
        f"{figure.filename} {figure.title or ''} {figure.caption} {figure.description or ''}"
    ).lower()

    # Normalize available sections
    norm_secs = {s.lower().replace("-", "_"): s for s in available_sections}

    # Find methodology / method
    method_sec = next(
        (
            orig
            for norm, orig in norm_secs.items()
            if "method" in norm or "system" in norm or "approach" in norm or "model" in norm
        ),
        None,
    )
    # Find results / experiment
    results_sec = next(
        (
            orig
            for norm, orig in norm_secs.items()
            if "result" in norm or "eval" in norm or "experiment" in norm or "benchmark" in norm
        ),
        None,
    )
    # Find discussion / limitations
    discussion_sec = next(
        (orig for norm, orig in norm_secs.items() if "disc" in norm or "analysis" in norm),
        None,
    )
    # Find introduction
    intro_sec = next((orig for norm, orig in norm_secs.items() if "intro" in norm), None)

    cat = classify_figure_category(figure)

    if cat in ("flowchart", "architecture_diagram"):
        return method_sec or intro_sec or (available_sections[0] if available_sections else None)

    if cat in ("graph", "experimental_result", "table_image"):
        return (
            results_sec
            or discussion_sec
            or method_sec
            or (available_sections[-1] if available_sections else None)
        )

    if cat == "screenshot":
        # Check if mobile app screenshot represents results/prototype or methodology
        if any(
            w in combined_text
            for w in ["app", "mobile", "interface", "prototype", "user", "client"]
        ):
            return (
                results_sec or method_sec or (available_sections[0] if available_sections else None)
            )
        return method_sec or results_sec or (available_sections[0] if available_sections else None)

    if cat == "photograph":
        return method_sec or results_sec or (available_sections[0] if available_sections else None)

    # Keyword fallback
    if any(
        w in combined_text for w in ["method", "algorithm", "architecture", "model", "pipeline"]
    ):
        return method_sec
    if any(w in combined_text for w in ["result", "accuracy", "performance", "metric", "score"]):
        return results_sec

    # Default to method or results if available
    return method_sec or results_sec or (available_sections[0] if available_sections else None)


def compute_figure_hash(figure: StructuredFigure) -> str:
    """Compute deterministic hash of figure content or key attributes for duplicate detection."""
    if figure.data_uri:
        clean = re.sub(r"^data:[^;]+;base64,", "", figure.data_uri).strip()
        return hashlib.sha256(clean.encode("utf-8")).hexdigest()
    if figure.storage_key:
        return hashlib.sha256(figure.storage_key.encode("utf-8")).hexdigest()
    # Fallback to filename + dimensions
    key = f"{figure.filename}:{figure.width}:{figure.height}:{figure.caption.strip().lower()}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def detect_duplicate_figures(figures: list[StructuredFigure]) -> list[StructuredFigure]:
    """Identify duplicate uploaded figures and mark duplicates as omitted."""
    seen_hashes: dict[str, str] = {}
    result: list[StructuredFigure] = []

    for fig in figures:
        fig_hash = compute_figure_hash(fig)
        if fig_hash in seen_hashes:
            dup_of = seen_hashes[fig_hash]
            result.append(
                fig.model_copy(
                    update={
                        "placement_status": "omitted",
                        "placement_rationale": f"Identified as duplicate of figure {dup_of}.",
                    }
                )
            )
        else:
            seen_hashes[fig_hash] = fig.id
            result.append(fig)

    return result


def inspect_figure_pixels(figure: StructuredFigure) -> dict[str, Any]:
    """Inspect real pixel dimensions, aspect ratio, asset hash, and print-readability metrics."""
    info: dict[str, Any] = {
        "width": figure.width,
        "height": figure.height,
        "asset_id": figure.asset_id,
        "quality_warnings": list(figure.quality_warnings or []),
        "aspect_ratio": (figure.width / figure.height) if figure.height > 0 else 1.0,
    }
    raw_bytes = decode_image_source(figure.data_uri or "") if figure.data_uri else None
    if raw_bytes:
        info["asset_id"] = (
            info["asset_id"] or f"ASSET-{hashlib.sha256(raw_bytes).hexdigest()[:10].upper()}"
        )
        try:
            with PILImage.open(io.BytesIO(raw_bytes)) as img:
                w, h = img.size
                info["width"] = w
                info["height"] = h
                info["aspect_ratio"] = (w / h) if h > 0 else 1.0
                warnings: list[str] = []
                if min(w, h) < 200:
                    warnings.append(
                        f"Low resolution ({w}x{h} px); axis labels or annotations may appear blurry in print."
                    )
                if info["aspect_ratio"] > 3.2:
                    warnings.append(
                        f"Very wide aspect ratio ({info['aspect_ratio']:.2f}:1); recommended for two-column full width."
                    )
                elif info["aspect_ratio"] < 0.35:
                    warnings.append(
                        f"Tall vertical aspect ratio ({w}x{h} px); verify column height fit."
                    )
                info["quality_warnings"] = warnings
        except Exception:
            info["quality_warnings"] = ["Could not decode image pixel header for dimension audit."]
    elif not info["asset_id"]:
        info["asset_id"] = f"ASSET-{compute_figure_hash(figure)[:10].upper()}"
    return info


def analyze_figures(
    figures: list[StructuredFigure],
    brief: ResearchBrief | None = None,
    available_sections: list[str] | None = None,
) -> list[StructuredFigure]:
    """Analyze all uploaded figures independently, inspect pixels, infer categories, detect duplicates, and map sections."""
    if not figures:
        return []

    sections = available_sections or (
        [s.id for s in getattr(brief.preferences, "desired_sections", [])]
        if brief and hasattr(brief, "preferences")
        else ["introduction", "methodology", "results", "discussion", "conclusion"]
    )

    # 1. Detect duplicates
    analyzed = detect_duplicate_figures(figures)

    # 2. Categorize, inspect pixels, and infer section mappings
    updated: list[StructuredFigure] = []
    for fig in analyzed:
        pixel_info = inspect_figure_pixels(fig)
        if fig.placement_status == "omitted":
            updated.append(
                fig.model_copy(
                    update={
                        "asset_id": pixel_info["asset_id"],
                        "width": pixel_info["width"],
                        "height": pixel_info["height"],
                        "image_dimensions": (
                            {"width": pixel_info["width"], "height": pixel_info["height"]}
                            if pixel_info["width"] > 0 and pixel_info["height"] > 0
                            else fig.image_dimensions
                        ),
                    }
                )
            )
            continue

        cat = classify_figure_category(fig)
        target_sec = infer_target_section(fig, sections)

        # Flag unclear or ambiguous figures
        is_ambiguous = (
            cat == "other"
            and not fig.title
            and (not fig.description or len(fig.description.strip()) < 10)
            and not fig.related_section
        )

        status = (
            "unplaced"
            if is_ambiguous
            else (fig.placement_status if fig.placement_status != "unplaced" else "suggested")
        )
        rationale = (
            "Flagged for user review: contextual purpose unclear from provided visual metadata."
            if is_ambiguous
            else (
                fig.placement_rationale
                or f"Contextually mapped to {target_sec or 'manuscript'} based on {cat} categorization."
            )
        )

        # Broad architecture diagrams, wide aspect (>1.75), or multi-panel charts default to full_width
        column_span = fig.column_span
        combined_meta = (
            f"{fig.filename} {fig.title or ''} {fig.caption} {fig.description or ''}".lower()
        )
        aspect = float(pixel_info["aspect_ratio"])
        is_multipanel = any(
            tok in combined_meta for tok in ("multi-panel", "multipanel", "(a)", "(b)", "subfig")
        )
        if (
            (cat == "architecture_diagram" and ("broad" in combined_meta or aspect >= 1.7))
            or aspect >= 1.85
            or is_multipanel
        ):
            column_span = "full_width"

        priority = (
            "high" if cat in ("architecture_diagram", "experimental_result", "graph") else "medium"
        )
        confidence = 0.55 if is_ambiguous else (0.9 if fig.related_section else 0.82)

        updated.append(
            fig.model_copy(
                update={
                    "asset_id": pixel_info["asset_id"],
                    "width": pixel_info["width"],
                    "height": pixel_info["height"],
                    "image_dimensions": (
                        {"width": pixel_info["width"], "height": pixel_info["height"]}
                        if pixel_info["width"] > 0 and pixel_info["height"] > 0
                        else fig.image_dimensions
                    ),
                    "category": cat,
                    "figure_type": cat,
                    "related_section": target_sec,
                    "related_section_id": target_sec,
                    "placement_status": status,
                    "placement_rationale": rationale,
                    "column_span": column_span,
                    "preferred_width": column_span,
                    "placement_priority": priority,
                    "analysis_confidence": confidence,
                    "quality_warnings": pixel_info["quality_warnings"] or None,
                }
            )
        )

    return updated
