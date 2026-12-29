#!/usr/bin/env python3
"""Contact sheets and before/after diffs for viewport matrix PNGs. Needs Pillow.

  viewport_sheet.py sheet <png dir> <out dir>         one sheet per screen
  viewport_sheet.py diff  <before dir> <after dir>    changed pixels per image
"""
import re
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

HEIGHT, GAP, LABEL, PER_ROW = 520, 16, 22, 5


def sheet(src, out):
    groups = {}
    for png in sorted(src.glob("*.png")):
        # <screen>_<nn>_<viewport>.png
        screen, name = re.fullmatch(r"(.+?)_(\d\d_.+)", png.stem).groups()
        groups.setdefault(screen, []).append((name, png))
    out.mkdir(parents=True, exist_ok=True)
    for screen, items in groups.items():
        tiles = []
        for name, png in items:
            image = Image.open(png).convert("RGB")
            image = image.resize((round(image.width * HEIGHT / image.height), HEIGHT))
            tiles.append((name, image))
        rows = [tiles[i : i + PER_ROW] for i in range(0, len(tiles), PER_ROW)]
        width = max(sum(t.width + GAP for _, t in row) for row in rows) + GAP
        canvas = Image.new("RGB", (width, len(rows) * (HEIGHT + LABEL + GAP) + GAP), "#808080")
        draw = ImageDraw.Draw(canvas)
        for r, row in enumerate(rows):
            x, y = GAP, GAP + r * (HEIGHT + LABEL + GAP)
            for name, tile in row:
                draw.text((x, y), name, fill="white")
                canvas.paste(tile, (x, y + LABEL))
                x += tile.width + GAP
        canvas.save(out / f"{screen}.png")
        print(out / f"{screen}.png")


def diff(before, after):
    names = {p.name for p in before.glob("*.png")} | {p.name for p in after.glob("*.png")}
    for name in sorted(names):
        a, b = before / name, after / name
        if not (a.exists() and b.exists()):
            print(f"  missing  {name} in {after if a.exists() else before}")
            continue
        x, y = Image.open(a).convert("RGB"), Image.open(b).convert("RGB")
        if x.size != y.size:
            print(f"     size  {name} {x.size} -> {y.size}")
            continue
        changed = ImageChops.difference(x, y).convert("L").point(lambda v: 255 if v > 8 else 0)
        share = changed.histogram()[255] / (x.width * x.height)
        print(f"{share:9.2%}  {name}  {changed.getbbox() or 'identical'}")


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] not in ("sheet", "diff"):
        sys.exit(__doc__)
    {"sheet": sheet, "diff": diff}[sys.argv[1]](Path(sys.argv[2]), Path(sys.argv[3]))
