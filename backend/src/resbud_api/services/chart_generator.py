"""Academic chart generation service for manuscript figures and visualizations."""

from __future__ import annotations

import io
import json
import logging
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

logger = logging.getLogger(__name__)

# Restrained, colorblind-safe and grayscale-distinguishable palette inspired by 2607.01904v3.pdf
ACADEMIC_COLORS = [
    "#1F5A8A",  # Deep steel blue
    "#C04D28",  # Muted vermilion
    "#2A7F62",  # Muted teal-green
    "#6B4C9A",  # Muted plum
    "#C88A1E",  # Ochre
    "#4B77BE",  # Slate blue
    "#555555",  # Neutral dark gray
]
LINE_STYLES = ["-", "--", "-.", ":"]
MARKERS = ["o", "s", "^", "D", "v"]
BAR_HATCHES = ["", "//", "..", "xx", "\\\\"]


def _apply_scientific_axis_style(ax: Any, show_grid_x: bool = False) -> None:
    """Apply clean, restrained publication styling matching 2607.01904v3.pdf."""
    ax.set_facecolor("white")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_linewidth(0.75)
    ax.spines["bottom"].set_linewidth(0.75)
    ax.spines["left"].set_color("#222222")
    ax.spines["bottom"].set_color("#222222")
    ax.yaxis.grid(True, linestyle="-", linewidth=0.45, color="#D4D4D4", alpha=0.8)
    if show_grid_x:
        ax.xaxis.grid(True, linestyle="-", linewidth=0.45, color="#E4E4E4", alpha=0.7)
    ax.set_axisbelow(True)
    ax.tick_params(
        axis="both", which="major", labelsize=7.5, width=0.7, length=3.0, colors="#222222"
    )


def _plot_single_axis(ax: Any, spec: dict[str, Any], panel_label: str | None = None) -> None:
    chart_type = str(spec.get("type", "bar")).lower()
    xlabel = str(spec.get("xlabel", ""))
    ylabel = str(spec.get("ylabel", "Value"))
    values = spec.get("values", [])
    series_list = spec.get("series")
    labels = spec.get("labels", [f"{i + 1}" for i in range(len(values))])

    if series_list and isinstance(series_list, list):
        # Multi-series line or bar chart
        for idx, s in enumerate(series_list):
            s_vals = s.get("values", [])
            s_name = str(s.get("name", f"Series {idx + 1}"))
            s_labels = s.get("labels", labels[: len(s_vals)])
            color = ACADEMIC_COLORS[idx % len(ACADEMIC_COLORS)]
            if chart_type == "line":
                ax.plot(
                    s_labels,
                    s_vals,
                    marker=MARKERS[idx % len(MARKERS)],
                    linestyle=LINE_STYLES[idx % len(LINE_STYLES)],
                    color=color,
                    linewidth=1.35,
                    markersize=3.6,
                    label=s_name,
                )
            else:
                n_series = len(series_list)
                width = min(0.72 / max(n_series, 1), 0.35)
                x_pos = [i + (idx - (n_series - 1) / 2.0) * width for i in range(len(s_vals))]
                ax.bar(
                    x_pos,
                    s_vals,
                    width=width * 0.92,
                    color=color,
                    edgecolor="#222222",
                    linewidth=0.55,
                    hatch=BAR_HATCHES[idx % len(BAR_HATCHES)],
                    label=s_name,
                )
                ax.set_xticks(range(len(s_labels)))
                ax.set_xticklabels(s_labels)
        _apply_scientific_axis_style(ax, show_grid_x=(chart_type == "line"))
        ax.legend(
            frameon=False,
            fontsize=7.0,
            loc="best",
            handlelength=1.8,
            borderpad=0.2,
        )
    elif chart_type == "line":
        ax.plot(
            labels,
            values,
            marker="o",
            linestyle="-",
            color=ACADEMIC_COLORS[0],
            linewidth=1.4,
            markersize=3.8,
            label=spec.get("series_name"),
        )
        _apply_scientific_axis_style(ax, show_grid_x=True)
        if spec.get("series_name"):
            ax.legend(frameon=False, fontsize=7.0, loc="best")
    elif chart_type == "scatter":
        ax.scatter(
            labels,
            values,
            color=ACADEMIC_COLORS[0],
            s=22,
            edgecolors="#222222",
            linewidths=0.5,
            alpha=0.88,
        )
        _apply_scientific_axis_style(ax, show_grid_x=True)
    else:
        num_bars = len(values)
        colors = [ACADEMIC_COLORS[i % len(ACADEMIC_COLORS)] for i in range(num_bars)]
        bars = ax.bar(
            labels,
            values,
            color=colors,
            width=0.52,
            edgecolor="#222222",
            linewidth=0.6,
        )
        _apply_scientific_axis_style(ax, show_grid_x=False)
        for bar in bars:
            h = bar.get_height()
            ax.annotate(
                f"{h:.1f}" if isinstance(h, float) else f"{h}",
                xy=(bar.get_x() + bar.get_width() / 2, h),
                xytext=(0, 2),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=7.0,
                color="#222222",
            )

    # Avoid duplicating the below-figure caption unless explicitly requested or multi-panel
    if spec.get("show_title") and spec.get("title"):
        ax.set_title(str(spec["title"]), fontsize=8.5, fontweight="bold", pad=5)
    elif panel_label and spec.get("panel_title"):
        ax.set_title(
            f"{panel_label} {spec['panel_title']}",
            fontsize=8.0,
            fontweight="bold",
            loc="left",
            pad=4,
        )
    elif panel_label:
        ax.set_title(panel_label, fontsize=8.5, fontweight="bold", loc="left", pad=4)

    if xlabel:
        ax.set_xlabel(xlabel, fontsize=7.8, labelpad=3)
    if ylabel:
        ax.set_ylabel(ylabel, fontsize=7.8, labelpad=3)


def render_academic_chart_from_spec(
    spec_text: str,
    fmt: str = "png",
    full_width: bool = False,
) -> bytes | None:
    """Parse declarative chart block and synthesize a publication-quality 300 DPI or vector chart."""
    try:
        spec = _parse_chart_spec(spec_text)
        panels = spec.get("panels")
        if not spec or ("values" not in spec and "series" not in spec and not panels):
            return None

        plt.rcParams.update(
            {
                "font.family": "sans-serif",
                "font.sans-serif": ["DejaVu Sans", "Open Sans", "Arial", "Helvetica"],
                "axes.edgecolor": "#222222",
                "figure.facecolor": "white",
                "savefig.facecolor": "white",
            }
        )

        if panels and isinstance(panels, list):
            n_panels = min(len(panels), 4)
            ncols = 2 if n_panels >= 2 else 1
            nrows = (n_panels + ncols - 1) // ncols
            fig_w = 7.10 if (full_width or ncols == 2) else 3.48
            fig_h = 2.15 * nrows
            fig, axes = plt.subplots(nrows, ncols, figsize=(fig_w, fig_h), dpi=300, squeeze=False)
            panel_letters = ["(A)", "(B)", "(C)", "(D)"]
            flat_axes = [ax for row in axes for ax in row]
            for idx, panel_spec in enumerate(panels[:n_panels]):
                _plot_single_axis(flat_axes[idx], panel_spec, panel_label=panel_letters[idx])
            for idx in range(n_panels, len(flat_axes)):
                flat_axes[idx].set_visible(False)
            fig.tight_layout(pad=0.8, w_pad=1.2, h_pad=1.1)
        else:
            fig_w = 7.10 if full_width else 3.48
            fig_h = 2.65 if full_width else 2.25
            fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=300)
            _plot_single_axis(ax, spec)
            fig.tight_layout(pad=0.5)

        buf = io.BytesIO()
        out_fmt = fmt.lower() if fmt.lower() in ("png", "pdf", "svg") else "png"
        fig.savefig(buf, format=out_fmt, dpi=300, bbox_inches="tight", pad_inches=0.04)
        plt.close(fig)
        return buf.getvalue()
    except Exception as exc:
        logger.warning("Failed to render academic chart from spec: %s", exc)
        return None


def _parse_chart_spec(text: str) -> dict[str, Any]:
    """Extract key-value pairs (or JSON) from declarative chart block."""
    stripped = text.strip()
    if stripped.startswith("{"):
        try:
            loaded = json.loads(stripped)
            if isinstance(loaded, dict):
                return loaded
        except Exception:
            pass

    spec: dict[str, Any] = {}
    for raw_line in stripped.split("\n"):
        line = raw_line.strip()
        if not line or ":" not in line:
            continue
        key, val = line.split(":", 1)
        key = key.strip().lower()
        val = val.strip()

        if val.startswith("[") and val.endswith("]"):
            try:
                loaded_list = json.loads(val)
                if isinstance(loaded_list, list):
                    spec[key] = loaded_list
                    continue
            except Exception:
                pass
            raw_items = [v.strip() for v in val[1:-1].split(",")]
            parsed_items: list[Any] = []
            for item in raw_items:
                try:
                    parsed_items.append(float(item) if "." in item else int(item))
                except ValueError:
                    parsed_items.append(item.strip("'\""))
            spec[key] = parsed_items
        elif val.lower() in ("true", "false"):
            spec[key] = val.lower() == "true"
        else:
            spec[key] = val.strip("'\"")
    return spec
