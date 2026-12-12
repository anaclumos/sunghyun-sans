# /// script
# requires-python = ">=3.11"
# dependencies = ["fonttools[woff]==4.67.0", "uharfbuzz==0.57.0", "skia-pathops==0.9.2"]
# ///
"""Check shaped text in the desktop fonts and the Latin web subsets."""

from __future__ import annotations

import io
import sys
import unicodedata
from pathlib import Path

import pathops
import uharfbuzz as hb
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
PAIRS = "Tầ Tề Tồ Yầ Yề Yồ Vầ Về Vồ Wầ Wề Wồ Wï Wī Wĩ Yï Yī Fï Wî Yî Vî Tî Fî fî".split()
DIGITS = "0123456789"
ALTERNATES = {
    "zero": "0", "cv01": "1", "cv02": "4", "cv03": "6", "cv04": "9", "cv09": "3", "cv13": "1",
    "ss01": "69", "ss02": "4", "ss06": "1469", "ss08": "3",
}


def shape(font: hb.Font, text: str, **features: int) -> list[tuple[int, int, int, int]]:
    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.guess_segment_properties()
    hb.shape(font, buffer, features)
    return [
        (glyph.codepoint, pos.x_advance, pos.x_offset, pos.y_offset)
        for glyph, pos in zip(buffer.glyph_infos, buffer.glyph_positions, strict=True)
    ]


def overlaps(font: hb.Font, glyphs: list[tuple[int, int, int, int]]) -> bool:
    paths = []
    x = 0
    for gid, advance, dx, dy in glyphs:
        path = pathops.Path()
        font.draw_glyph_with_pen(gid, path.getPen())
        paths.append(path.transform(translateX=x + dx, translateY=dy))
        x += advance
    return pathops.op(*paths, pathops.PathOp.INTERSECTION).area > 1


def figure_problems(font: hb.Font, disambiguated: bool) -> list[str]:
    found = []
    base = shape(font, DIGITS, tnum=1)
    for setting in ("", *ALTERNATES, "zero ss06", "zero cv13", "ss01 ss02 ss08"):
        features = dict.fromkeys(setting.split(), 1)
        run = shape(font, DIGITS, tnum=1, **features)
        if len(run) != 10 or not all(g[0] for g in run) or len({g[1] for g in run}) != 1:
            found.append(f"tnum {setting}: expected ten equal digits, got {[g[1] for g in run]}")
            continue
        if disambiguated:
            continue
        if run == shape(font, DIGITS, **features):
            found.append(f"tnum {setting}: proportional forms did not change")
        for tag in features:
            for digit in ALTERNATES[tag]:
                if len(base) == 10 and run[int(digit)][0] == base[int(digit)][0]:
                    found.append(f"tnum {setting}: missing alternate {digit}")
    return found


def problems(font: hb.Font, disambiguated: bool) -> list[str]:
    found = figure_problems(font, disambiguated)
    for text in PAIRS:
        glyphs = shape(font, text)
        if len(glyphs) != 2 or not all(g[0] for g in glyphs):
            found.append(f"{text}: missing glyph or unexpected substitution")
        elif overlaps(font, glyphs):
            found.append(f"{text}: outlines overlap")
        if glyphs != shape(font, unicodedata.normalize("NFD", text)):
            found.append(f"{text}: decomposed accents shape differently")

    for arrow in ("->", "=>", "<-", "<->", "<=>"):
        if len(shape(font, arrow)) != 1 or len(shape(font, arrow, calt=0)) != 1:
            found.append(f"{arrow}: expected an arrow independent of calt")
        if len(shape(font, arrow, clig=0)) != len(arrow):
            found.append(f"{arrow}: clig=0 did not restore the typed characters")
    for text in ("<-3", "<="):
        if len(shape(font, text)) != len(text):
            found.append(f"{text}: unexpected arrow in comparison")
    if shape(font, "1x2") == shape(font, "1x2", calt=0):
        found.append("calt did not substitute the multiplication sign")
    for text in ("1x2", "A:B", "a:b"):
        if shape(font, text) != shape(font, text, clig=0):
            found.append(f"{text}: disabling arrows changed contextual punctuation")
    return found


def main() -> None:
    failures = []
    fonts = sorted((ROOT / "fonts/otf").glob("*.otf"))
    if not fonts:
        sys.exit("No OTF fonts to check")
    for path in fonts:
        ttf = ROOT / "fonts/ttf" / path.with_suffix(".ttf").name
        subset = ROOT / "dist/web/woff2-dynamic-subset" / f"{path.stem}.subset.0.woff2"
        with TTFont(subset) as web:
            web.flavor = None
            data = io.BytesIO()
            web.save(data)
        full = hb.Font(hb.Face(path.read_bytes()))
        latin = hb.Font(hb.Face(data.getvalue()))
        for file, font in ((path, full), (ttf, hb.Font(hb.Face(ttf.read_bytes()))), (subset, latin)):
            for problem in problems(font, path.name.startswith("SunghyunSansDisambiguated-")):
                failures.append(f"{file.name}: {problem}")
        for text in ("Té", "“A”", "“Tầng” café", "AV"):
            original = shape(full, text)
            grouped = shape(latin, text)
            if not all(g[0] for g in grouped) or [g[1:] for g in original] != [g[1:] for g in grouped]:
                failures.append(f"{subset.name}: {text} lost glyphs or spacing")
    if failures:
        sys.exit("\n".join(failures))
    print(f"Checked accents, tabular figures, arrows and punctuation in {len(fonts)} weights across OTF, TTF and web subsets")


if __name__ == "__main__":
    main()
