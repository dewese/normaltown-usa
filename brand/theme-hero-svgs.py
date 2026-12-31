#!/usr/bin/env python3
"""Recolour the post hero art so it answers to the reader's light/dark setting.

Every hero is drawn with exactly three colours: #0F0F0F canvas, #FFFFFF line art,
#4FC7B4 teal accent (older heroes used #2DD4FF turquoise, which is handled the same way). This rewrites each one to carry semantic classes plus a small internal
stylesheet, so a single file matches the light theme and the dark one. Browsers honour a `prefers-color-scheme` query inside an SVG
even when it is loaded through <img>, so nothing needs a second file.

Idempotent: a file that already has the stylesheet only has its colours refreshed, so to
change the palette, edit PALETTE (and the variables in build.py) and run this again.

Each post's .png twin is the picture shown when the post is shared. Whenever a hero is
themed or recoloured, its .png is redrawn from it in the light palette, so shares match
the site. That step uses headless Chromium if there is one, else cairosvg; with neither,
the .png is left alone and a warning says so.

Run from the repo root:  python3 brand/theme-hero-svgs.py
Redraw every share image:  python3 brand/theme-hero-svgs.py --png
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import pathlib
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import build  # noqa: E402  (the builder owns the category rules)

ROOT = pathlib.Path(__file__).resolve().parent.parent
POSTS = ROOT / "Posts"

BG, INK, ACCENT = "#0F0F0F", "#FFFFFF", "#4FC7B4"
# Heroes drawn before 2026-11-02 used the old turquoise accent; it maps to the same role.
LEGACY_ACCENT = "#2DD4FF"

# light, dark
PALETTE = {
    "bg":  ("#DCEEEE", "#12292F"),
    "ink": ("#0B2F35", "#EAF6F6"),
    "ac":  ("#0E6F63", "#4FC7B4"),
}
# Bitcoin posts used to keep the cyan (#0E7490 / #2DD4FF). Since 2026-11-02 every post
# uses the same teal, at David's request; the name stays so the call sites read the same.
PALETTE_BITCOIN = PALETTE

ROLE = {BG: "bg", INK: "ink", ACCENT: "ac", LEGACY_ACCENT: "ac"}
MARKER = "normaltown-theme"


def stylesheet(pal):
    light = "".join(f".f-{k}{{fill:{v[0]}}}.s-{k}{{stroke:{v[0]}}}" for k, v in pal.items())
    dark = "".join(f".f-{k}{{fill:{v[1]}}}.s-{k}{{stroke:{v[1]}}}" for k, v in pal.items())
    return (f'<style id="{MARKER}">{light}'
            f'@media (prefers-color-scheme:dark){{{dark}}}</style>')


def convert_tag(tag):
    """Swap a tag's hard-coded fill/stroke for the matching class."""
    classes = []

    def take(attr, prefix):
        nonlocal tag
        m = re.search(rf'\s{attr}="({BG}|{INK}|{ACCENT}|{LEGACY_ACCENT})"', tag, re.I)
        if not m:
            return
        classes.append(f"{prefix}-{ROLE[m.group(1).upper()]}")
        tag = tag.replace(m.group(0), "", 1)

    take("fill", "f")
    take("stroke", "s")
    if not classes:
        return tag
    existing = re.search(r'\sclass="([^"]*)"', tag)
    if existing:
        merged = existing.group(1) + " " + " ".join(classes)
        return tag.replace(existing.group(0), f' class="{merged}"', 1)
    return re.sub(r'^<[\w:-]+', lambda m: f'{m.group(0)} class="{" ".join(classes)}"', tag, count=1)


def convert(path, pal):
    src = path.read_text(encoding="utf-8")
    if MARKER in src:
        # Already themed: only bring its colours up to date with PALETTE.
        out = re.sub(rf'<style id="{MARKER}">.*?</style>', lambda m: stylesheet(pal), src, count=1, flags=re.S)
        if out == src:
            return False
        path.write_text(out, encoding="utf-8")
        return True
    out = re.sub(r'<[a-zA-Z][^>]*?/?>', lambda m: convert_tag(m.group(0)), src)
    # Root <svg> keeps fill="none"; drop the stylesheet in right after it.
    out = re.sub(r'(<svg\b[^>]*>)', r'\1\n' + stylesheet(pal).replace('\\', '\\\\'), out, count=1)
    leftover = [c for c in (BG, INK, ACCENT, LEGACY_ACCENT) if c in out.replace(stylesheet(pal), "")]
    if leftover:
        print(f"  WARN {path}: unconverted {leftover}", file=sys.stderr)
    path.write_text(out, encoding="utf-8")
    return True


FONT = ROOT / "brand" / "fonts" / "Manrope.ttf"


def find_chromium():
    # Claude's cloud sessions keep it under /opt/pw-browsers
    found = ["/opt/pw-browsers/chromium_headless_shell", "/opt/pw-browsers/chromium"]
    found += [p for n in ("chromium", "chromium-browser", "google-chrome") if (p := shutil.which(n))]
    return next((p for p in found if os.path.isfile(p) and os.access(p, os.X_OK)), None)


def share_svg(svg, pal):
    """The hero with only its light colours, whatever theme the renderer prefers."""
    light = "".join(f".f-{k}{{fill:{v[0]}}}.s-{k}{{stroke:{v[0]}}}" for k, v in pal.items())
    return re.sub(rf'<style id="{MARKER}">.*?</style>', lambda m: f"<style>{light}</style>",
                  svg.read_text(encoding="utf-8"), count=1, flags=re.S)


def render_png(svg, pal, chromium):
    """Draw svg's .png twin at 1200x1200. Returns False if it could not be drawn."""
    art, png = share_svg(svg, pal), svg.with_suffix(".png")
    with tempfile.TemporaryDirectory() as tmp:
        out = pathlib.Path(tmp) / "out.png"
        try:
            if chromium:
                page = pathlib.Path(tmp) / "page.html"
                page.write_text(
                    f'<!doctype html><meta charset="utf-8"><style>@font-face{{font-family:Manrope;'
                    f'font-weight:200 800;src:url("{FONT.as_uri()}")}}html,body{{margin:0;overflow:hidden}}'
                    f'svg{{display:block;width:1200px;height:1200px}}</style>{art}', encoding="utf-8")
                subprocess.run([chromium, "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                                "--allow-file-access-from-files", "--force-device-scale-factor=1",
                                f"--user-data-dir={tmp}/profile", "--window-size=1200,1200",
                                "--virtual-time-budget=2000", f"--screenshot={out}", page.as_uri()],
                               check=True, capture_output=True, timeout=60)
            else:
                import cairosvg
                cairosvg.svg2png(bytestring=art.encode("utf-8"), write_to=str(out),
                                 output_width=1200, output_height=1200)
        except (ImportError, OSError, subprocess.SubprocessError):
            return False
        if not out.exists():
            return False
        shutil.copyfile(out, png)
    return True


def is_bitcoin(folder):
    """Reuse the builder's own classifier rather than re-deriving it.

    No post declares `Category | Bitcoin`; the bitcoin hub is assembled from an explicit
    slug list plus a keyword sniff on the title. Guessing that again here would drift the
    moment build.py changes, so import the real thing.
    """
    pub = folder / "publish.md"
    article = folder / "article.md"
    if not pub.exists() or not article.exists():
        return False
    pub_text = pub.read_text(encoding="utf-8")
    slug = build._row_value(pub_text, "URL slug") or ""
    category = build._row_value(pub_text, "Category") or ""
    title = ""
    for line in article.read_text(encoding="utf-8").split("\n"):
        if line.startswith("# "):
            title = line[2:].strip()
            break
    return build.classify(category, title, slug.strip("`")) == "bitcoin"


def main():
    done = skipped = 0
    redraw = []
    # post heroes, plus the art beside the Start Here / CrowdHealth / Resources / FAQ /
    # Contact pages (site/page-art/)
    for svg in sorted(POSTS.glob("*/*/*/*.svg")) + sorted((ROOT / "site" / "page-art").glob("*.svg")):
        pal = PALETTE_BITCOIN if POSTS in svg.parents and is_bitcoin(svg.parent) else PALETTE
        changed = convert(svg, pal)
        if changed:
            done += 1
        else:
            skipped += 1
        if POSTS in svg.parents and (changed or "--png" in sys.argv):
            redraw.append((svg, pal))
    print(f"themed {done} hero svgs, {skipped} already done")
    if redraw:
        chromium = find_chromium()
        with ThreadPoolExecutor(4) as pool:
            ok = list(pool.map(lambda job: render_png(*job, chromium), redraw))
        print(f"redrew {sum(ok)} share images")
        for (svg, _), good in zip(redraw, ok):
            if not good:
                print(f"  WARN {svg.with_suffix('.png')}: not redrawn (needs Chromium or cairosvg)", file=sys.stderr)


if __name__ == "__main__":
    main()
