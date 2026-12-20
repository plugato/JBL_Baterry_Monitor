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
    fit = ' textLength="54" lengthAdjust="spacingAndGlyphs"' if len(text) >= 3 else ""
    size = 32 if len(text) >= 3 else 40
    bg = "#424242" if stale else ("#1e1e1e" if is_muted else number_icon_color(percent))
    fg = "#9e9e9e" if stale else "#ffffff"
    headset = (
        f'<path d="M10 20 a12 12 0 0 1 24 0" fill="none" stroke="{fg}" stroke-width="3.5" stroke-linecap="round"/>'
        f'<rect x="5" y="17" width="8" height="12" rx="3.5" fill="{fg}"/>'
        f'<rect x="31" y="17" width="8" height="12" rx="3.5" fill="{fg}"/>'
    )
    # Microphone badge (top-right), always visible: white+green = mic on, red+slash = muted.
    badge_bg = "#d32f2f" if is_muted else ("#9e9e9e" if stale else "#ffffff")
    mic = "#ffffff" if is_muted else ("#424242" if stale else "#1b5e20")
    badge = (
        f'<circle cx="52" cy="13" r="11" fill="{badge_bg}"/>'
        f'<rect x="49.5" y="6" width="5" height="9" rx="2.5" fill="{mic}"/>'
        f'<path d="M46.5 12.5 a5.5 5.5 0 0 0 11 0" fill="none" stroke="{mic}" stroke-width="1.8" stroke-linecap="round"/>'
        f'<line x1="52" y1="18" x2="52" y2="20.5" stroke="{mic}" stroke-width="1.8" stroke-linecap="round"/>'
    )
    if is_muted:
        badge += '<line x1="45" y1="21" x2="59" y2="5" stroke="#ffffff" stroke-width="3" stroke-linecap="round"/>'
    # Muted: dark body + thick red border, so it cannot be confused with the level colours.
    border = ""
    if is_muted:
        border = '<rect x="2.5" y="2.5" width="59" height="59" rx="13" fill="none" stroke="#ff1744" stroke-width="5"/>'
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">'
        f'<rect x="1" y="1" width="62" height="62" rx="14" fill="{bg}"/>'
        f"{border}{headset}{badge}"
        f'<text x="32" y="60" text-anchor="middle" font-family="DejaVu Sans, sans-serif" '
        f'font-weight="bold" font-size="{size}" fill="{fg}"{fit}>{text}</text>'
        "</svg>"
    )


def number_icon_dir() -> str:
    base = os.environ.get("XDG_RUNTIME_DIR") or os.path.dirname(cache_path())
    return os.path.join(base, "jbl-quantum910-tray", "icons")


def ensure_number_icon(percent: int, is_muted: bool, icon_dir: str, stale: bool = False) -> str:
    """Write the icon file (PNG when GdkPixbuf can rasterize SVG, else SVG) and return its icon name."""
    name = f"jbl-quantum910-v6-{percent}{'-muted' if is_muted else ''}{'-stale' if stale else ''}"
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
