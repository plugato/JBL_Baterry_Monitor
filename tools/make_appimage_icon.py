#!/usr/bin/env python3
"""Gera o ícone do AppImage (PNG quadrado) usando só a stdlib.

Uso: python3 tools/make_appimage_icon.py saida.png
Desenho: fundo escuro arredondado com um fone de ouvido roxo.
"""
import struct
import sys
import zlib

W = H = 256
BG = (26, 29, 38, 255)
PURPLE = (124, 92, 255, 255)
PURPLE_DARK = (86, 62, 178, 255)


def in_round_rect(x, y, x0, y0, x1, y1, r):
    if x < x0 or x > x1 or y < y0 or y > y1:
        return False
    cx = min(max(x, x0 + r), x1 - r)
    cy = min(max(y, y0 + r), y1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def render():
    rows = []
    cx, cy, band_r, band_t = 128.0, 150.0, 74.0, 18.0
    for y in range(H):
        row = []
        for x in range(W):
            if not in_round_rect(x, y, 8, 8, W - 8, H - 8, 48):
                row.append((0, 0, 0, 0))
                continue
            color = BG
            # arco da bandana (meia-circunferência superior)
            d = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
            if y <= cy and band_r - band_t <= d <= band_r:
                color = PURPLE
            # conchas (earcups)
            if in_round_rect(x, y, 38, 138, 76, 204, 14) or in_round_rect(
                x, y, 180, 138, 218, 204, 14
            ):
                color = PURPLE_DARK
            # mic: haste diagonal + ponta
            t = (y - 196.0) / 40.0
            if 0.0 <= t <= 1.0:
                mic_x = 205.0 - 55.0 * t
                if (x - mic_x) ** 2 + (y - (196.0 + 40.0 * t)) ** 2 <= 36:
                    color = PURPLE
                if (x - 150.0) ** 2 + (y - 232.0) ** 2 <= 49:
                    color = PURPLE
            row.append(color)
        rows.append(row)
    return rows


def write_png(path, rows):
    raw = b"".join(
        b"\x00" + b"".join(struct.pack("BBBB", *px) for px in row) for row in rows
    )

    def chunk(tag, data):
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 6, 0, 0, 0)
    with open(path, "wb") as f:
        f.write(
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b"")
        )


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "icon.png"
    write_png(out, render())
    print(f"OK: {out}")
