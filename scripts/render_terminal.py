#!/usr/bin/env python3
"""Render real LongTail Scout text output as README screenshots/GIF.

Optional developer tool; the scout itself has no third-party dependencies.
Requires Pillow: python3 -m pip install Pillow
"""

from __future__ import annotations

import argparse
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1600, 1000
BG = (7, 17, 13)
PANEL = (14, 29, 22)
TEXT = (237, 247, 240)
MUTED = (169, 194, 178)
ACCENT = (53, 208, 127)
FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansMono-Regular.ttf",
]
BOLD_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansMono-Bold.ttf",
]


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    for candidate in BOLD_CANDIDATES if bold else FONT_CANDIDATES:
        if Path(candidate).is_file():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default(size=size)


def wrapped_lines(text: str, max_lines: int) -> list[str]:
    lines: list[str] = []
    for raw in text.splitlines():
        if not raw.strip():
            lines.append("")
            continue
        indent = "  " if raw.startswith("  ") else ""
        wrapped = textwrap.wrap(
            raw.strip(),
            width=104,
            subsequent_indent=indent + "  ",
            break_long_words=False,
            break_on_hyphens=False,
        )
        lines.extend((indent + line) if index == 0 else line for index, line in enumerate(wrapped))
        if len(lines) >= max_lines:
            break
    return lines[:max_lines]


def render(title: str, text: str, max_lines: int = 34, height: int = HEIGHT) -> Image.Image:
    image = Image.new("RGB", (WIDTH, height), BG)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((36, 36, WIDTH - 36, height - 36), radius=28, fill=PANEL, outline=(36, 68, 52), width=2)
    for index, color in enumerate([(255, 107, 107), (244, 201, 93), ACCENT]):
        x = 76 + index * 42
        draw.ellipse((x, 72, x + 24, 96), fill=color)
    draw.text((230, 66), title, font=font(30, bold=True), fill=TEXT)
    draw.line((72, 126, WIDTH - 72, 126), fill=(36, 68, 52), width=2)
    y = 148
    body_font = font(23)
    for line in wrapped_lines(text, max_lines):
        color = ACCENT if line.startswith("#") or "Structural score" in line else TEXT
        if line.startswith("Sources:") or line.startswith("Data by"):
            color = MUTED
        draw.text((76, y), line, font=body_font, fill=color)
        y += 24
        if y > height - 70:
            break
    return image


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--title", required=True)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--max-lines", type=int, default=34)
    parser.add_argument("--height", type=int, default=HEIGHT)
    args = parser.parse_args()
    text = Path(args.input).read_text(encoding="utf-8")
    image = render(args.title, text, args.max_lines, args.height)
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    image.save(args.output, optimize=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
