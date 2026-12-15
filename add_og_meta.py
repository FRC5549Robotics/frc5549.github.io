#!/usr/bin/env python3
"""Manage Open Graph tags, sitemap.xml, and robots.txt.

The site itself never hardcodes a deploy URL, so run this *after* the fork's
Pages site exists, e.g.:

    python3 add_og_meta.py --base https://theirname.github.io/their-repo

- Without --base: strips URL-dependent tags (og:url, og:image) from every page
  and removes sitemap.xml / robots.txt.
- With --base: inserts the full og:/twitter block after each page's description
  meta, and writes sitemap.xml + robots.txt for that base URL.

Idempotent: safe to re-run; existing og/twitter tags are replaced in place.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent
SITE_NAME = "Gryphon Robotics"
OG_IMAGE = "assets/images/Screenshot-2025-12-04-at-9.55.55-PM-Photoroom.png"

TITLE_RE = re.compile(r"<title>(.*?)</title>", re.S)
DESC_RE = re.compile(r'<meta name="description" content="(.*?)">', re.S)
DESC_ANCHOR = re.compile(r'(<meta name="description" content=".*?">)', re.S)
OG_BLOCK_RE = re.compile(
    r'\n<meta (?:property="og:[^"]+"|name="twitter:card")[^>]*>')


def page_url(base: str, page: Path) -> str:
    rel = page.relative_to(ROOT).as_posix()
    if rel == "index.html":
        return base + "/"
    return base + "/" + quote(rel[: -len("index.html")])


def build_tags(page: Path, base: str | None) -> str:
    text = page.read_text(encoding="utf-8")
    title = html.unescape(TITLE_RE.search(text).group(1)).strip()
    desc = html.unescape(DESC_RE.search(text).group(1)).strip()
    tags = [
        f'<meta property="og:site_name" content="{html.escape(SITE_NAME, quote=True)}">',
        f'<meta property="og:title" content="{html.escape(title, quote=True)}">',
        f'<meta property="og:description" content="{html.escape(desc, quote=True)}">',
        '<meta property="og:type" content="website">',
    ]
    if base:
        tags.append(f'<meta property="og:url" content="{page_url(base, page)}">')
        tags.append(f'<meta property="og:image" '
                    f'content="{base + "/" + quote(OG_IMAGE)}">')
        tags.append(f'<meta property="og:image:alt" '
                    f'content="{html.escape(title, quote=True)}">')
        tags.append('<meta name="twitter:card" content="summary_large_image">')
    return "".join("\n" + tag for tag in tags)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default=None,
                        help="Public site root, e.g. https://user.github.io/repo "
                             "(omit to strip URL-dependent tags instead)")
    args = parser.parse_args()
    base = (args.base or "").rstrip("/")

    pages = sorted([ROOT / "index.html", *ROOT.glob("*/index.html"),
                    *ROOT.glob("*/*/index.html")])
    for page in pages:
        text = page.read_text(encoding="utf-8")
        stripped = OG_BLOCK_RE.sub("", text)
        new_text, count = DESC_ANCHOR.subn(
            lambda m: m.group(1) + build_tags(page, base or None), stripped, count=1)
        if count != 1:
            print(f"SKIP (no description meta): {page.relative_to(ROOT)}", file=sys.stderr)
            continue
        page.write_text(new_text, encoding="utf-8")

    sitemap = ROOT / "sitemap.xml"
    robots = ROOT / "robots.txt"
    if base:
        lines = ['<?xml version="1.0" encoding="UTF-8"?>',
                 '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
        for page in pages:
            lines.append(f"  <url><loc>{page_url(base, page)}</loc></url>")
        lines.append("</urlset>")
        sitemap.write_text("\n".join(lines) + "\n", encoding="utf-8")
        robots.write_text(f"User-agent: *\nAllow: /\n\nSitemap: {base}/sitemap.xml\n",
                          encoding="utf-8")
        action = f"inserted tags, sitemap.xml, and robots.txt for {base}"
    else:
        for path in (sitemap, robots):
            path.unlink(missing_ok=True)
        action = "stripped URL-dependent tags; removed sitemap.xml and robots.txt"
    print(f"{len(pages)} page(s): {action}")
    return 0


if __name__ == "__main__":
    sys.exit(main())