# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Creative image: generate it once per run, then turn it into a DSP creative.

The Creative agent only writes the image prompt. This module turns that prompt
into the picture the Creative tab shows (Stable Diffusion 3.5 on Bedrock), then
composes the finished ad unit for activation: the picture cover-cropped to an exact
DSP display size with the chosen variant's headline, tagline and call to action on
the brand-coloured band and the brand mark in the corner. One model call per run;
every variant and every re-pick is a Pillow operation on the same picture.
"""

from __future__ import annotations

from pathlib import Path

from . import models

# Engine aspect (from the top-allocated channel) -> closest standard DSP display size.
# DSP rejects anything that is not an exact standard size, and caps files at 200 KB.
DSP_SIZES = {
    "9:16": (300, 600),   # half page: closest to a vertical phone creative
    "1:1": (300, 250),    # medium rectangle
    "16:9": (300, 250),   # no wide DSP size is close to 16:9; 300x250 crops least
}
DEFAULT_DSP_SIZE = (300, 250)
MAX_BYTES = 200_000


def generate_creative_image(creative: dict, out_path: str | Path) -> str:
    """Render the Creative agent's image prompt. Raises models.ModelUnavailable."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    return models.generate_image(
        creative["image_prompt"],
        out_path=str(out),
        negative_prompt=creative.get("image_negative_prompt", models.DEFAULT_NEGATIVE_PROMPT),
        aspect_ratio=creative.get("image_aspect", "1:1"),
    )


def dsp_size_for(aspect: str | None) -> tuple[int, int]:
    return DSP_SIZES.get(aspect or "", DEFAULT_DSP_SIZE)


def _cover_crop(src: Path, w: int, h: int):
    """Scale src to cover w x h and keep the top: the Creative agent composes the hero
    in the upper two-thirds and leaves the bottom third quiet, so trimming the bottom
    loses the least."""
    from PIL import Image

    img = Image.open(src).convert("RGB")
    scale = max(w / img.width, h / img.height)
    img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    left = (img.width - w) // 2
    return img.crop((left, 0, left + w, h))


def _save_under_cap(img, out: Path) -> Path:
    """Save as PNG; if that beats the DSP's 200 KB cap, fall back to JPEG at
    decreasing quality (photographic content compresses badly as PNG)."""
    img.save(out, "PNG", optimize=True)
    if out.stat().st_size > MAX_BYTES:
        out.unlink()
        out = out.with_suffix(".jpg")
        for quality in (90, 80, 70, 60, 50, 40):
            img.save(out, "JPEG", quality=quality, optimize=True)
            if out.stat().st_size <= MAX_BYTES:
                break
    return out


def crop_for_dsp(src_path: str | Path, aspect: str | None = None) -> dict | None:
    """Cover-crop src to the DSP size for `aspect`, saved next to src under 200 KB.

    Returns {"path", "width", "height"}, or None if Pillow is unavailable.
    """
    try:
        import PIL  # noqa: F401
    except ImportError:
        return None
    w, h = dsp_size_for(aspect)
    src = Path(src_path)
    img = _cover_crop(src, w, h)
    out = _save_under_cap(img, src.with_name(f"{src.stem}_dsp_{w}x{h}.png"))
    return {"path": str(out), "width": w, "height": h}


# ----------------------------------------------------------------- composed creative
# The Creative tab draws the copy as an HTML overlay on top of the picture; the DSP only
# receives a file. compose_for_dsp bakes the same overlay (headline, tagline, CTA pill,
# brand badge) into the cropped image so the creative that reaches the DSP is a complete
# ad unit. Colour rules mirror frontend/src/AdCard.tsx: band = darkest palette colour,
# accent = most saturated other colour, text colour by luminance.

LOGO_DIR = Path(__file__).resolve().parent.parent / "data" / "brand_guidelines" / "logos"


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)) if len(h) == 6 else (30, 41, 59)


def _luminance(hex_color: str) -> float:
    r, g, b = _hex_to_rgb(hex_color)
    return 0.299 * r + 0.587 * g + 0.114 * b


def _saturation(hex_color: str) -> float:
    r, g, b = (c / 255 for c in _hex_to_rgb(hex_color))
    return max(r, g, b) - min(r, g, b)


def pick_band_color(palette: list[str]) -> str:
    """Darkest palette colour for the text band; neutral slate if everything is light."""
    valid = [p for p in palette if len(p.lstrip("#")) == 6]
    if not valid:
        return "#1e293b"
    darkest = min(valid, key=_luminance)
    return darkest if _luminance(darkest) < 200 else "#1e293b"


def pick_accent_color(palette: list[str], band: str) -> str:
    """Most saturated palette colour that is neither the band nor near-white."""
    others = [p for p in palette if len(p.lstrip("#")) == 6 and p.lower() != band.lower()]
    candidates = [p for p in others if _luminance(p) < 240]
    if not candidates:
        return others[0] if others else "#8b5cf6"
    return max(candidates, key=_saturation)


def text_color_on(hex_color: str) -> str:
    return "#ffffff" if _luminance(hex_color) < 140 else "#0f172a"


def logo_path(brand_slug: str | None) -> Path | None:
    """Pre-generated brand mark under data/brand_guidelines/logos, if the brand has one."""
    if not brand_slug:
        return None
    p = LOGO_DIR / f"{brand_slug}.png"
    return p if p.exists() else None


def _font(size: int):
    """Pillow's bundled TrueType face, so the creative renders the same everywhere."""
    from PIL import ImageFont

    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old Pillow: bitmap font only
        return ImageFont.load_default()


def _wrap(draw, text: str, font, max_width: int, max_lines: int) -> list[str]:
    words, lines, line = text.split(), [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) <= max_width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
        if len(lines) == max_lines:
            break
    if line and len(lines) < max_lines:
        lines.append(line)
    if len(lines) == max_lines and " ".join(lines) != text.strip():
        lines[-1] = lines[-1][: max(1, len(lines[-1]) - 3)].rstrip() + "..."
    return lines


def _draw_badge(img, draw, brand_name: str, brand_slug: str | None, accent: str, scale: float):
    """Brand mark top-left: the pre-generated logo when the brand has one, otherwise a
    monogram disc in the accent colour. Returns nothing; draws in place."""
    from PIL import Image

    size = round(34 * scale)
    pad = round(8 * scale)
    logo = logo_path(brand_slug)
    if logo:
        mark = Image.open(logo).convert("RGBA").resize((size, size), Image.LANCZOS)
        img.paste(mark, (pad, pad), mark)
    else:
        initials = "".join(w[0] for w in brand_name.split()[:2]).upper() or "AD"
        draw.ellipse((pad, pad, pad + size, pad + size), fill=accent)
        font = _font(round(size * 0.48))
        tw = draw.textlength(initials, font=font)
        draw.text((pad + (size - tw) / 2, pad + size * 0.22), initials, font=font, fill=text_color_on(accent))
    # Wordmark next to the mark, on a translucent dark pill so it reads on any photo.
    font = _font(round(11 * scale))
    label = brand_name[:28]
    tw = draw.textlength(label, font=font)
    x0, y0 = pad + size + round(6 * scale), pad + round(size * 0.22)
    draw.rounded_rectangle((x0 - 5, y0 - 3, x0 + tw + 5, y0 + round(13 * scale)), radius=round(7 * scale),
                           fill=(15, 23, 42, 170))
    draw.text((x0, y0), label, font=font, fill="#ffffff")


def _draw_tag(draw, w: int, text: str, scale: float):
    """Small top-right tag (variant, version, time) so a viewer in the DSP console can
    tell which creative is which. A demo aid; drop `tag` for production ads."""
    font = _font(round(9 * scale))
    tw = draw.textlength(text, font=font)
    pad = round(8 * scale)
    x1, y0 = w - pad, pad
    draw.rounded_rectangle((x1 - tw - 8, y0, x1, y0 + round(14 * scale)), radius=round(5 * scale), fill=(15, 23, 42, 170))
    draw.text((x1 - tw - 4, y0 + 2), text, font=font, fill="#ffffff")


def compose_for_dsp(src_path: str | Path, aspect: str | None, *, variant: dict, brand_name: str,
                    brand_slug: str | None = None, palette: list[str] | None = None,
                    tag: str | None = None, out_name: str | None = None) -> dict | None:
    """Crop src to its DSP size and bake the ad unit into it: brand badge top-left, an
    optional identifying tag top-right, and the variant's headline, tagline and CTA on
    the bottom band, in the brand palette. Saved next to src under 200 KB.

    Returns {"path", "width", "height", "band", "accent"}, or None without Pillow.
    """
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None
    palette = palette or []
    w, h = dsp_size_for(aspect)
    scale = w / 300  # all layout constants are tuned for the 300 px wide sizes
    src = Path(src_path)
    img = _cover_crop(src, w, h).convert("RGBA")
    band = pick_band_color(palette)
    accent = pick_accent_color(palette, band)
    text_on_band, text_on_accent = text_color_on(band), text_color_on(accent)
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    headline = str(variant.get("headline") or "").strip()
    tagline = str(variant.get("tagline") or "").strip()
    cta = str(variant.get("cta") or "").strip()
    head_font, tag_font, cta_font = _font(round(17 * scale)), _font(round(11 * scale)), _font(round(11 * scale))
    pad = round(12 * scale)
    head_lines = _wrap(draw, headline, head_font, w - 2 * pad, 2) if headline else []
    # Tall sizes always get two tagline lines; the 300x250 keeps its picture unless the
    # headline fits on one line, in which case the second line costs nothing.
    max_tag_lines = 2 if (h > 300 or len(head_lines) <= 1) else 1
    tag_lines = _wrap(draw, tagline, tag_font, w - 2 * pad, max_tag_lines) if tagline else []
    line_h, tag_h = round(20 * scale), round(14 * scale)
    cta_h = round(22 * scale) if cta else 0
    band_h = pad + len(head_lines) * line_h + (len(tag_lines) * tag_h + round(4 * scale) if tag_lines else 0) \
        + (cta_h + round(8 * scale) if cta else 0) + pad
    band_h = min(band_h, h // 2)
    top = h - band_h

    # Soft edge then solid band (same construction as the HTML overlay).
    br, bg_, bb = _hex_to_rgb(band)
    fade = round(10 * scale)
    for i in range(fade):
        alpha = int(255 * (i + 1) / fade)
        draw.line([(0, top - fade + i), (w, top - fade + i)], fill=(br, bg_, bb, alpha))
    draw.rectangle((0, top, w, h), fill=(br, bg_, bb, 255))

    y = top + pad
    for line in head_lines:
        draw.text((pad, y), line, font=head_font, fill=text_on_band, stroke_width=1, stroke_fill=text_on_band)
        y += line_h
    if tag_lines:
        y += round(4 * scale)
        for line in tag_lines:
            draw.text((pad, y), line, font=tag_font, fill=text_on_band)
            y += tag_h
    if cta:
        y += round(8 * scale)
        tw = draw.textlength(cta, font=cta_font)
        draw.rounded_rectangle((pad, y, pad + tw + round(20 * scale), y + cta_h), radius=cta_h // 2, fill=accent)
        draw.text((pad + round(10 * scale), y + round(5 * scale)), cta, font=cta_font, fill=text_on_accent)

    _draw_badge(img, draw, brand_name, brand_slug, accent, scale)
    if tag:
        _draw_tag(draw, w, tag, scale)

    composed = Image.alpha_composite(img, overlay).convert("RGB")
    name = out_name or f"{src.stem}_dsp_{w}x{h}"
    out = _save_under_cap(composed, src.with_name(f"{name}.png"))
    return {"path": str(out), "width": w, "height": h, "band": band, "accent": accent}
