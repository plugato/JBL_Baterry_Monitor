"""Tray icons: theme icon names and the SVG/PNG icon with the percentage drawn in it."""

from __future__ import annotations

import os
from typing import Optional

from .cache import cache_path

def battery_icon_name(percent: Optional[int], is_muted: bool = False) -> str:
    """Get icon name based on battery level and mute status."""
    if is_muted:
        return "microphone-sensitivity-muted-symbolic"
    if percent is None:
        return "battery-missing-symbolic"
    if percent >= 95:
        return "battery-full-symbolic"
    if percent >= 75:
        return "battery-good-symbolic"
    if percent >= 40:
        return "battery-medium-symbolic"
    if percent >= 15:
        return "battery-low-symbolic"
    return "battery-caution-symbolic"


def number_icon_color(percent: int) -> str:
    if percent >= 40:
        return "#2e7d32"
    if percent >= 15:
        return "#f9a825"
    return "#c62828"


def render_number_icon_svg(percent: int, is_muted: bool = False, stale: bool = False) -> str:
    """
    Square icon: a headset drawn on top and the battery percentage below, so it reads as
    "the headset's battery" at tray size. Some trays (e.g. COSMIC) ignore AppIndicator labels
    and only draw the icon, so everything has to be in it.
    Colour follows the level (green/yellow/red). Muted: red strike-through. Stale (headset
    unreachable): dark gray with dimmed text, so an old value doesn't look current.
    """
    text = str(percent)
    fit = ' textLength="52" lengthAdjust="spacingAndGlyphs"' if len(text) >= 3 else ""
    size = 22 if len(text) >= 3 else 26
    bg = "#424242" if stale else number_icon_color(percent)
    fg = "#9e9e9e" if stale else "#ffffff"
    headset = (
        f'<path d="M16 25 a16 16 0 0 1 32 0" fill="none" stroke="{fg}" stroke-width="4" stroke-linecap="round"/>'
        f'<rect x="10" y="22" width="9" height="14" rx="4" fill="{fg}"/>'
        f'<rect x="45" y="22" width="9" height="14" rx="4" fill="{fg}"/>'
    )
    strike = '<line x1="6" y1="58" x2="58" y2="6" stroke="#ff1744" stroke-width="7" stroke-linecap="round"/>' if is_muted else ""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">'
        f'<rect x="1" y="1" width="62" height="62" rx="14" fill="{bg}"/>'
        f"{headset}"
        f'<text x="32" y="59" text-anchor="middle" font-family="DejaVu Sans, sans-serif" '
        f'font-weight="bold" font-size="{size}" fill="{fg}"{fit}>{text}</text>'
        f"{strike}</svg>"
    )


def number_icon_dir() -> str:
    base = os.environ.get("XDG_RUNTIME_DIR") or os.path.dirname(cache_path())
    return os.path.join(base, "jbl-quantum910-tray", "icons")


def ensure_number_icon(percent: int, is_muted: bool, icon_dir: str, stale: bool = False) -> str:
    """Write the icon file (PNG when GdkPixbuf can rasterize SVG, else SVG) and return its icon name."""
    name = f"jbl-quantum910-v3-{percent}{'-muted' if is_muted else ''}{'-stale' if stale else ''}"
    png, svg_path = os.path.join(icon_dir, f"{name}.png"), os.path.join(icon_dir, f"{name}.svg")
    if os.path.exists(png) or os.path.exists(svg_path):
        return name
    os.makedirs(icon_dir, exist_ok=True)
    svg = render_number_icon_svg(percent, is_muted, stale)
    try:
        import gi  # type: ignore

        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf  # type: ignore

        loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
        loader.write(svg.encode("utf-8"))
        loader.close()
        loader.get_pixbuf().savev(png, "png", [], [])
    except Exception:
        with open(svg_path, "w", encoding="utf-8") as f:
            f.write(svg)
    return name
