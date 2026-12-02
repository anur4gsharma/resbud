"""Robust in-memory image normalization and scaling for academic document rendering."""

from __future__ import annotations

import base64
import io
import logging
import re

from PIL import Image as PILImage
from PIL import ImageChops, ImageFile, ImageOps

ImageFile.LOAD_TRUNCATED_IMAGES = True

logger = logging.getLogger(__name__)

# Max resolution in pixels for embedded document figures to ensure crisp 300 DPI
# two-column print clarity (514 pt / 72 * 300 ≈ 2142 px) without bloating memory.
MAX_FIGURE_PIXEL_DIM = 2400

# Base64 data URI pattern
DATA_URI_PATTERN = re.compile(r"^data:[^;]+;base64,", re.IGNORECASE)


def decode_image_source(img_src: str) -> bytes | None:
    """Safely decode an image source string (data URI or raw base64) into bytes."""
    try:
        clean = img_src.strip()
        if "#" in clean:
            clean = clean.split("#", 1)[0]
        if "base64," in clean:
            clean = clean.split("base64,", 1)[1]
        # Remove any whitespace or newline characters inserted during transmission
        clean = re.sub(r"\s+", "", clean)
        # Pad base64 if needed
        padding = len(clean) % 4
        if padding:
            clean += "=" * (4 - padding)
        return base64.b64decode(clean)
    except Exception as exc:
        logger.warning("Failed to decode base64 image data: %s", exc)
        return None


def _trim_excess_white_margins(img: PILImage.Image, pad_px: int = 6) -> PILImage.Image:
    """Trim large uniform white borders (>6% on a side) while preserving a small safety margin."""
    try:
        w, h = img.size
        if w < 80 or h < 80:
            return img
        bg = PILImage.new("RGB", (w, h), (255, 255, 255))
        diff = ImageChops.difference(img, bg)
        # Ignore faint compression noise (<= 10 per channel)
        diff = diff.point(lambda x: 0 if x <= 10 else 255)
        bbox = diff.getbbox()
        if not bbox:
            return img
        left, top, right, bottom = bbox
        trimmed_x = left + (w - right)
        trimmed_y = top + (h - bottom)
        if trimmed_x > w * 0.06 or trimmed_y > h * 0.06:
            crop_box = (
                max(0, left - pad_px),
                max(0, top - pad_px),
                min(w, right + pad_px),
                min(h, bottom + pad_px),
            )
            if crop_box[2] - crop_box[0] >= 32 and crop_box[3] - crop_box[1] >= 32:
                return img.crop(crop_box)
    except Exception:
        pass
    return img


def process_image_for_document(
    img_bytes: bytes,
    max_width_pt: float = 420.0,
    max_height_pt: float = 300.0,
    trim_whitespace: bool = True,
) -> tuple[io.BytesIO, float, float] | None:
    """Safely normalize and scale an image for ReportLab PDF or Word DOCX rendering.

    Handles:
    - Supported formats: PNG, JPG, JPEG, WebP, GIF, BMP, TIFF.
    - Transparent backgrounds (RGBA, LA, palette-with-alpha flattened over solid white).
    - Animated GIF files using a documented first-frame policy.
    - EXIF orientation (rotated smartphone camera photos).
    - Excess white margin trimming on plots/diagrams without clipping content.
    - Lossless PNG preservation for diagrams/charts/screenshots (JPEG reserved for photos).
    - Publication-grade scaling preserving aspect ratio within column/page bounds.
    """
    if not img_bytes:
        return None

    try:
        with PILImage.open(io.BytesIO(img_bytes)) as raw_img:
            orig_format = (raw_img.format or "").upper()
            # 1. Documented first-frame policy for animated GIFs or multi-page formats
            try:
                raw_img.seek(0)
            except Exception:
                pass

            # 2. Correct EXIF orientation (e.g. mobile photo taken in portrait)
            try:
                oriented_img = ImageOps.exif_transpose(raw_img)
            except Exception:
                oriented_img = raw_img

            working_img = oriented_img if oriented_img is not None else raw_img

            # 3. Handle color modes and transparency cleanly onto a pure white canvas
            if working_img.mode in ("RGBA", "LA") or (
                working_img.mode == "P" and "transparency" in working_img.info
            ):
                rgba_img = working_img.convert("RGBA")
                white_bg = PILImage.new("RGB", rgba_img.size, (255, 255, 255))
                alpha_channel = rgba_img.split()[3]
                white_bg.paste(rgba_img, mask=alpha_channel)
                normalized_img = white_bg
            elif working_img.mode != "RGB":
                normalized_img = working_img.convert("RGB")
            else:
                normalized_img = working_img

            if trim_whitespace and orig_format != "JPEG":
                normalized_img = _trim_excess_white_margins(normalized_img)

            orig_w, orig_h = normalized_img.size
            if orig_w <= 0 or orig_h <= 0:
                return None

            # 4. Downscale oversized images exceeding 300 DPI two-column budget
            if orig_w > MAX_FIGURE_PIXEL_DIM or orig_h > MAX_FIGURE_PIXEL_DIM:
                scale = min(MAX_FIGURE_PIXEL_DIM / orig_w, MAX_FIGURE_PIXEL_DIM / orig_h)
                new_w = max(1, int(orig_w * scale))
                new_h = max(1, int(orig_h * scale))
                normalized_img = normalized_img.resize((new_w, new_h), PILImage.Resampling.LANCZOS)
                orig_w, orig_h = normalized_img.size

            # 5. Preserve lossless PNG for line-art/charts/diagrams; use quality=92 JPEG for photos
            out_buf = io.BytesIO()
            if orig_format == "JPEG":
                normalized_img.save(out_buf, format="JPEG", quality=92, optimize=True)
            else:
                normalized_img.save(out_buf, format="PNG", optimize=True)
            out_buf.seek(0)

            # 6. Compute target document dimensions in points (72 pt/inch)
            aspect = orig_h / max(orig_w, 1)
            # Fill column/page width appropriately for publication clarity (at least 82% of max_width_pt
            # for landscape/square figures, unless height constraint governs portrait figures)
            natural_w_300dpi = orig_w * 72.0 / 300.0
            preferred_min_w = min(max_width_pt, max_width_pt * 0.85)
            target_w = float(min(max_width_pt, max(preferred_min_w, natural_w_300dpi)))
            target_h = float(target_w * aspect)

            # Restrict maximum height to avoid page or column frame overflow
            if target_h > max_height_pt:
                target_h = float(max_height_pt)
                target_w = float(target_h / aspect)

            if target_w > max_width_pt:
                target_w = float(max_width_pt)
                target_h = float(target_w * aspect)

            return out_buf, target_w, target_h

    except Exception as exc:
        logger.warning("Failed to normalize image for document: %s", exc)
        return None
