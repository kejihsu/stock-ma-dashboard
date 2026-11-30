#!/usr/bin/env python3
"""
使用 Python 內建函式庫產生乾淨的深色均線戰情 App 圖示（PNG 180x180 與 512x512）。
"""

import math
import struct
import zlib
from pathlib import Path

DOCS_DIR = Path(__file__).resolve().parent.parent / "docs"


def write_png(path: Path, width: int, height: int, rgba_rows: list[bytes]) -> None:
    def chunk(chunk_type: bytes, data: bytes) -> bytes:
        c = chunk_type + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + row for row in rgba_rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, level=9))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(png)


def dist_point_to_segment(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx, dy = x2 - x1, y2 - y1
    if dx == 0 and dy == 0:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def blend(bg: tuple[int, int, int], fg: tuple[int, int, int], alpha: float) -> tuple[int, int, int]:
    a = max(0.0, min(1.0, alpha))
    return (
        int(bg[0] * (1 - a) + fg[0] * a),
        int(bg[1] * (1 - a) + fg[1] * a),
        int(bg[2] * (1 - a) + fg[2] * a),
    )


def render_icon(size: int) -> list[bytes]:
    # Normalized polyline points for MA20 (emerald) and MA60 (amber) and subtle bars
    green_pts = [(0.16, 0.70), (0.36, 0.56), (0.54, 0.62), (0.74, 0.34), (0.85, 0.25)]
    amber_pts = [(0.16, 0.77), (0.40, 0.68), (0.62, 0.55), (0.85, 0.43)]
    bars = [
        (0.20, 0.78, 0.84, (58, 128, 246)),
        (0.35, 0.67, 0.84, (58, 128, 246)),
        (0.50, 0.71, 0.84, (240, 86, 86)),
        (0.65, 0.50, 0.84, (47, 214, 123)),
        (0.80, 0.38, 0.84, (47, 214, 123)),
    ]

    rows: list[bytes] = []
    for y in range(size):
        ny = (y + 0.5) / size
        row = bytearray(size * 4)
        for x in range(size):
            nx = (x + 0.5) / size

            # Deep navy gradient background
            bg = (
                int(11 + 10 * (1 - ny)),
                int(16 + 14 * (1 - ny)),
                int(24 + 20 * (1 - ny)),
            )

            # Subtle inner card glow
            if 0.08 <= nx <= 0.92 and 0.08 <= ny <= 0.92:
                d_edge = min(nx - 0.08, 0.92 - nx, ny - 0.08, 0.92 - ny)
                if d_edge < 0.012:
                    bg = blend(bg, (90, 120, 165), 0.22)

            # Subtle horizontal guide lines
            for gy in (0.30, 0.55, 0.80):
                if abs(ny - gy) < 0.004 and 0.14 <= nx <= 0.86:
                    bg = blend(bg, (140, 165, 200), 0.12)

            # Background bars
            for bx, top_y, bot_y, bcol in bars:
                if abs(nx - bx) <= 0.036 and top_y <= ny <= bot_y:
                    bg = blend(bg, bcol, 0.22)

            # Amber MA line
            d_amber = min(
                dist_point_to_segment(nx, ny, x1, y1, x2, y2)
                for (x1, y1), (x2, y2) in zip(amber_pts, amber_pts[1:])
            )
            if d_amber < 0.030:
                alpha = max(0.0, 1.0 - max(0.0, d_amber - 0.014) / 0.016)
                bg = blend(bg, (245, 176, 65), alpha * 0.85)

            # Emerald MA line with soft glow
            d_green = min(
                dist_point_to_segment(nx, ny, x1, y1, x2, y2)
                for (x1, y1), (x2, y2) in zip(green_pts, green_pts[1:])
            )
            if d_green < 0.075:
                bg = blend(bg, (47, 214, 123), (1.0 - d_green / 0.075) * 0.22)
            if d_green < 0.034:
                alpha = max(0.0, 1.0 - max(0.0, d_green - 0.019) / 0.015)
                bg = blend(bg, (56, 232, 138), alpha)

            # Highlight dot at latest point
            d_dot = math.hypot(nx - green_pts[-1][0], ny - green_pts[-1][1])
            if d_dot < 0.055:
                bg = blend(bg, (255, 255, 255), max(0.0, 1.0 - max(0.0, d_dot - 0.025) / 0.030) * 0.95)

            idx = x * 4
            row[idx] = bg[0]
            row[idx + 1] = bg[1]
            row[idx + 2] = bg[2]
            row[idx + 3] = 255
        rows.append(bytes(row))
    return rows


def main() -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    for filename, size in [("apple-touch-icon.png", 180), ("icon-512.png", 512)]:
        rows = render_icon(size)
        out = DOCS_DIR / filename
        write_png(out, size, size, rows)
        print(f"Generated {out} ({size}x{size})")


if __name__ == "__main__":
    main()
