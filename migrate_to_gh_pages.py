#!/usr/bin/env python3
"""Convert the scraped Squarespace mirror into a standalone GitHub Pages site.

The scraper saved each page with a full copy of Squarespace's runtime (tens of
thousands of bytes of inline JSON, loader scripts and theme CSS).  This tool
keeps only the real page content, extracts the navigation, localises the
referenced images/downloads, and writes clean semantic HTML with a small local
stylesheet and a tiny menu script.

Usage:
    python3 migrate_to_gh_pages.py                       # scrape dir -> repo root
    python3 migrate_to_gh_pages.py --output /tmp/site    # preview elsewhere
    python3 migrate_to_gh_pages.py --dry-run             # report only
    python3 migrate_to_gh_pages.py --prune-source        # delete raw scrape dirs

The generated pages use pretty URLs (for example ``about/index.html`` is
served as ``/about/``) and relative links/asset paths, so the site works from
a repo subpath as well as from a custom domain.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import re
import shutil
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover - Python 3.9+ has zoneinfo
    ZoneInfo = None

SITE_DOMAIN = "frc5549.squarespace.com"
SCRAPE_DIRS = (
    SITE_DOMAIN,
    "images.squarespace-cdn.com",
    "static1.squarespace.com",
    "definitions.sqspcdn.com",
    "file.squarespace-cdn.com",
)

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}

# Elements that never contain real page content.
DROP_TAGS = {"script", "style", "noscript", "svg", "meta", "link", "base", "form", "input"}

# JS-only Squarespace UI whose static markup duplicates the real content
# (e.g. slideshow thumbnail strips shown next to the full-size gallery).
DROP_CLASSES = {
    "sqs-gallery-thumbnails",
    "sqs-gallery-controls",
    "sqs-slideshow-controls",
    "sqs-carousel-controls",
    "v6-visually-hidden",
    "image-layout-empty-state-node",
}

# Keep these tags, stripping all of their Squarespace attributes.
KEEP_TAGS = {
    "p", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li",
    "blockquote", "pre", "code", "strong", "em", "b", "i", "br", "hr",
    "figure", "figcaption", "table", "thead", "tbody", "tfoot", "tr",
    "td", "th", "caption", "time", "small", "sup", "sub", "section",
    "article", "details", "summary",
}

SITE_CSS = """\
:root {
  /* WCAG AA on white (>= 4.5:1) and with white text on the button. */
  --green: #4f8000;
  --green-dark: #3d6300;
  --ink: #272727;
  --muted: #666;
  --line: #e3e6df;
  --bg: #fff;
  --max: 1120px;
  /* The original theme used Proxima Nova + Montserrat via Typekit.  These
     local stacks keep the same geometric feel without external fonts. */
  --font-display: "proxima-nova", "Avenir Next", Avenir, "Century Gothic", "Trebuchet MS", sans-serif;
  --font-text: "Montserrat", "Avenir Next", "Segoe UI", system-ui, sans-serif;
}

* { box-sizing: border-box; }

html { scroll-behavior: smooth; }

@media (prefers-reduced-motion: reduce) {
  html { scroll-behavior: auto; }
  *, *::before, *::after {
    animation-duration: .01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: .01ms !important;
  }
}

body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font: 16px/1.65 system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
}

img { max-width: 100%; height: auto; display: block; }
a { color: var(--green-dark); }
a:hover { color: var(--green); }

.skip-link {
  position: absolute;
  left: -999px;
  top: 0;
  background: var(--ink);
  color: #fff;
  padding: .6rem 1rem;
  z-index: 100;
}
.skip-link:focus, .skip-link:focus-visible { left: 0; }

:focus-visible {
  outline: 3px solid var(--green-dark);
  outline-offset: 2px;
}

.site-header {
  border-bottom: 1px solid var(--line);
  background: #fff;
  position: sticky;
  top: 0;
  z-index: 20;
}
.header-inner {
  max-width: var(--max);
  margin: 0 auto;
  padding: .5rem 1.25rem;
  display: flex;
  align-items: center;
  gap: 1rem;
  min-height: 68px;
}
.brand {
  display: flex;
  align-items: center;
  gap: .7rem;
  color: var(--ink);
  font-weight: 700;
  font-size: 1.1rem;
  text-decoration: none;
  margin-right: auto;
}
.brand img { width: 44px; height: 44px; object-fit: contain; }
.brand span span { display: block; font-size: .72rem; font-weight: 500; color: var(--muted); }

.nav-toggle {
  display: none;
  border: 1px solid var(--line);
  background: #fff;
  border-radius: 6px;
  padding: .45rem .8rem;
  font: inherit;
  cursor: pointer;
}
.site-nav > ul {
  display: flex;
  flex-wrap: wrap;
  gap: .1rem 1rem;
  list-style: none;
  margin: 0;
  padding: 0;
}
.site-nav li { position: relative; }
.site-nav a, .site-nav summary {
  display: block;
  padding: .35rem .1rem;
  color: var(--ink);
  text-decoration: none;
  cursor: pointer;
  white-space: nowrap;
}
.site-nav a:hover, .site-nav a[aria-current="page"], .site-nav summary:hover { color: var(--green-dark); }
.site-nav details > ul {
  display: none;
  position: absolute;
  left: 0;
  top: 100%;
  min-width: 15rem;
  padding: .4rem 0;
  background: #fff;
  border: 1px solid var(--line);
  box-shadow: 0 8px 22px rgb(0 0 0 / 10%);
  list-style: none;
  z-index: 30;
}
.site-nav details[open] > ul { display: block; }
.site-nav details > ul a { padding: .3rem 1rem; white-space: normal; }
.site-nav summary::after { content: " \\25be"; font-size: .7em; }

.hero {
  background: var(--ink);
  color: #fff;
  overflow: hidden;
}
.hero img { width: 100%; max-height: 420px; object-fit: cover; opacity: .6; }
.hero-text {
  max-width: 956px;
  margin: -7rem auto 0;
  padding: 0 1.25rem 3rem;
  position: relative;
  color: #fff;
  text-align: center;
  text-shadow: 0 2px 18px rgb(0 0 0 / 55%);
}
.hero-text p { margin: .4rem auto; }
/* letter-spacing adds a trailing gap after the last glyph, which makes
   centered text look shifted left.  Matching padding-left cancels it. */
.hero-text .welcome {
  --tracking: .32em;
  font-family: var(--font-text);
  font-size: 1.15rem;
  letter-spacing: var(--tracking);
  padding-left: var(--tracking);
}
.hero-text .banner-title {
  --tracking: .12em;
  font-family: var(--font-display);
  font-size: clamp(2.2rem, 5.5vw, 4.2rem);
  font-weight: 800;
  line-height: 1.05;
  letter-spacing: var(--tracking);
  padding-left: var(--tracking);
  text-transform: uppercase;
}
.hero-text .banner-subtitle {
  --tracking: .34em;
  font-family: var(--font-text);
  font-size: 1.25rem;
  font-weight: 500;
  letter-spacing: var(--tracking);
  padding-left: var(--tracking);
}
.hero.no-image .hero-text { margin: 0 auto; padding: 4rem 1.25rem 3.5rem; }

main { max-width: var(--max); margin: 0 auto; padding: 2.5rem 1.25rem 4rem; min-height: 55vh; }
.page-content > :first-child { margin-top: 0; }
.page-content h1, .page-content h2 { line-height: 1.25; }
.page-content h2 { margin-top: 2rem; }
.page-content img { margin: 1rem auto; border-radius: 3px; }
/* Several sponsor/logo images are white with a transparent background, so
   the original site placed them on black.  An opaque photo simply covers it. */
.page-content figure { margin: 1.5rem 0; text-align: center; background: #000; }
.page-content figcaption { font-size: .85rem; color: #ccc; }

.button {
  display: inline-block;
  background: var(--green);
  color: #fff;
  border-radius: 4px;
  padding: .55rem 1.1rem;
  text-decoration: none;
  font-weight: 600;
}
.button:hover { background: var(--green-dark); color: #fff; }

.countdown {
  margin: 2rem 0;
  padding: 1.5rem;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: #fafbf8;
  text-align: center;
}
.countdown h2 { margin: 0 0 1rem; }
.countdown-units {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: .5rem 2rem;
}
.countdown-unit { display: flex; flex-direction: column; min-width: 4.5rem; }
.countdown-unit strong {
  color: var(--green-dark);
  font-size: 2.4rem;
  line-height: 1.1;
  font-variant-numeric: tabular-nums;
}
.countdown-label {
  color: var(--muted);
  font-size: .78rem;
  letter-spacing: .08em;
  text-transform: uppercase;
}
.countdown-date { margin: 1rem 0 0; color: var(--muted); font-size: .9rem; }
.countdown.is-finished strong { color: var(--ink); }

.columns {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: .5rem 2rem;
  margin: 1.5rem 0;
}
.columns.columns-3 { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.columns.columns-4 { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.column > :first-child { margin-top: 0; }
.column img { width: 100%; }
/* The four home-page feature tiles should have equally sized image areas. */
.columns-4 figure { margin: 0 0 1.25rem; aspect-ratio: 1; background: #000; }
.columns-4 figure img {
  width: 100%;
  height: 100%;
  margin: 0;
  object-fit: contain;
  display: block;
}

.download { font-weight: 600; }

.gallery {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(210px, 1fr));
  gap: .75rem;
  margin: 1.5rem 0;
}
.gallery-item { display: block; overflow: hidden; border-radius: 3px; }
.gallery-item img { width: 100%; height: 200px; object-fit: cover; background: #eee; }

.post { padding: 1.5rem 0 2rem; border-bottom: 1px solid var(--line); }
.post:last-child { border-bottom: 0; }
.post-date { color: var(--muted); font-size: .9rem; margin-top: 0; }

.video-embed { max-width: 100%; margin: 1.5rem auto; }
.video-embed iframe { width: 100%; height: auto; aspect-ratio: 16 / 9; border: 0; }

.site-footer { border-top: 1px solid var(--line); background: #fafbf8; }
.footer-inner {
  max-width: var(--max);
  margin: 0 auto;
  padding: 1.8rem 1.25rem;
  display: flex;
  flex-wrap: wrap;
  gap: .5rem 2rem;
  justify-content: space-between;
  color: var(--muted);
  font-size: .9rem;
}

@media (max-width: 820px) {
  /* Without JavaScript the menu stays visible; with JavaScript it collapses. */
  .site-nav { display: block; width: 100%; }
  .js .nav-toggle { display: block; }
  .js .site-nav { display: none; }
  .js .site-nav.is-open { display: block; }
  .site-nav > ul { display: block; }
  .site-nav details > ul { position: static; box-shadow: none; border: 0; padding-left: 1rem; }
  .header-inner { flex-wrap: wrap; }
  .hero-text { margin-top: -3rem; padding-bottom: 2rem; }
  .hero-text .banner-title { --tracking: .08em; font-size: clamp(1.9rem, 9vw, 2.8rem); }
  .hero-text .welcome, .hero-text .banner-subtitle { --tracking: .18em; }
  .columns, .columns.columns-3, .columns.columns-4 { grid-template-columns: 1fr; }
}
"""

SITE_JS = """\
/* Progressive enhancement: the mobile menu only collapses if this file runs. */
document.documentElement.classList.add('js');

document.addEventListener('DOMContentLoaded', function () {
  var button = document.querySelector('.nav-toggle');
  var nav = document.getElementById('site-nav');
  if (button && nav) {
    function setNavOpen(open) {
      nav.classList.toggle('is-open', open);
      button.setAttribute('aria-expanded', open ? 'true' : 'false');
    }

    button.addEventListener('click', function () {
      setNavOpen(!nav.classList.contains('is-open'));
    });
    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape' && nav.classList.contains('is-open')) {
        setNavOpen(false);
        button.focus();
      }
    });
    document.addEventListener('click', function (event) {
      var target = event.target;
      if (target && target.closest && (nav.contains(target) || button.contains(target))) return;
      setNavOpen(false);
    });
    nav.addEventListener('click', function (event) {
      var target = event.target;
      if (target && target.closest && target.closest('a, button')) setNavOpen(false);
    });
    window.addEventListener('resize', function () {
      if (window.innerWidth > 820) setNavOpen(false);
    });
  }

  document.querySelectorAll('.countdown[data-deadline]').forEach(function (timer) {
    var deadline = Number(timer.getAttribute('data-deadline')) * 1000;
    if (!deadline) return;

    var fields = {};
    ['days', 'hours', 'minutes', 'seconds'].forEach(function (unit) {
      fields[unit] = timer.querySelector('[data-countdown="' + unit + '"]');
    });

    function pad(value) {
      return value < 10 ? '0' + value : String(value);
    }

    function tick() {
      var remaining = Math.max(0, deadline - Date.now());
      var seconds = Math.floor(remaining / 1000);
      var values = {
        days: Math.floor(seconds / 86400),
        hours: Math.floor((seconds % 86400) / 3600),
        minutes: Math.floor((seconds % 3600) / 60),
        seconds: seconds % 60
      };
      Object.keys(fields).forEach(function (unit) {
        if (fields[unit]) fields[unit].textContent = pad(values[unit]);
      });
      if (!remaining) {
        timer.classList.add('is-finished');
        var note = timer.querySelector('.countdown-date');
        if (note) note.textContent = 'Kickoff has started!';
        window.clearInterval(interval);
      }
    }

    tick();
    var interval = window.setInterval(tick, 1000);
  });
});
"""


@dataclass
class Node:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list = field(default_factory=list)  # Node | str


class DOMParser(HTMLParser):
    """Build a small forgiving DOM; enough for well-formed scraped pages."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("document")
        self.stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = Node(tag, {k: v or "" for k, v in attrs})
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.stack[-1].children.append(Node(tag, {k: v or "" for k, v in attrs}))

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data: str) -> None:
        self.stack[-1].children.append(data)

    def handle_comment(self, data: str) -> None:
        pass


def walk(node: Node):
    yield node
    for child in node.children:
        if isinstance(child, Node):
            yield from walk(child)


def classes(node: Node) -> set[str]:
    return set(node.attrs.get("class", "").split())


def has_class(node: Node, name: str) -> bool:
    return name in classes(node)


def find_id(root: Node, ident: str) -> Node | None:
    return next((n for n in walk(root) if n.attrs.get("id") == ident), None)


def find_class(root: Node, name: str) -> Node | None:
    return next((n for n in walk(root) if isinstance(n, Node) and has_class(n, name)), None)


def descendants(node: Node, tag: str):
    return (n for n in walk(node) if n is not node and n.tag == tag)


def text_of(node: Node) -> str:
    parts: list[str] = []

    def collect(n: Node) -> None:
        for child in n.children:
            if isinstance(child, str):
                parts.append(child)
            else:
                collect(child)

    collect(node)
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def all_nodes(nodes: list):
    yield from walk(Node("document", children=nodes))


def raw_text(node: Node) -> str:
    """Text with the original spacing preserved (Squarespace used it for columns)."""
    parts: list[str] = []

    def collect(n: Node) -> None:
        for child in n.children:
            if isinstance(child, str):
                parts.append(child)
            else:
                collect(child)

    collect(node)
    return "".join(parts)


def split_wide_gap(text: str, minimum: int = 6) -> tuple[str, str] | None:
    """Split text at its widest run of spaces, if both sides are non-empty."""
    gaps = list(re.finditer(r"[ \t\u00a0]{%d,}" % minimum, text))
    if not gaps:
        return None
    gap = max(gaps, key=lambda match: len(match.group()))
    left, right = text[:gap.start()].strip(), text[gap.end():].strip()
    if not left or not right:
        return None
    return left, right


class Converter:
    def __init__(self, source: Path, output: Path, verbose: bool = False) -> None:
        self.source = source
        self.output = output
        self.verbose = verbose
        self.used_assets: dict[str, Path] = {}  # relative output path -> source path
        self.asset_names: dict[str, str] = {}  # source path -> output filename
        self.content_names: dict[str, str] = {}  # image content hash -> output filename
        self.missing: set[str] = set()
        self.pages: list[str] = []
        self.nav: list = []
        self.logo_rel: str = ""
        self.favicon_rel: str = ""
        self.page_heading: str = ""
        self.current_heading: str = ""

    # ---------- asset handling -------------------------------------------------

    def source_file(self, url: str) -> Path | None:
        """Resolve a scraped URL to the file on disk, or None if not scraped."""
        raw = url.strip()
        if raw.startswith("//"):
            raw = "https:" + raw
        if raw.startswith(("http://", "https://")):
            parts = urlsplit(raw)
            host = parts.netloc.lower()
            if host.startswith("assets.squarespace.com"):
                return None
            raw = (host if ("squarespace" in host or "sqspcdn" in host) else "") \
                + parts.path + ("?" + parts.query if parts.query else "")
        raw = re.sub(r"^\.\./+", "", raw).lstrip("/")
        raw = raw.split("#", 1)[0]
        path_part, _, query = raw.partition("?")

        fmt = re.search(r"(?:^|&)format=(\d+w)", query)
        candidates: list[str] = []
        if fmt:
            candidates.append(path_part + "@format=" + fmt.group(1))
        candidates.append(path_part)

        for candidate in candidates:
            candidate = unquote(candidate)
            if candidate.startswith("images.squarespace-cdn.com/"):
                path = self.source.parent / candidate
            elif candidate.startswith("static1.squarespace.com/"):
                path = self.source.parent / candidate
            elif candidate.startswith("s/"):
                path = self.source / candidate
            else:
                continue
            if path.is_file():
                return path
        return None

    def register_asset(self, url: str, kind: str = "images") -> str | None:
        """Return a site-root-relative asset URL, registering the file for copy."""
        path = self.source_file(url)
        if path is None:
            if url and not url.startswith(("http://", "https://", "//")):
                self.missing.add(url)
            return None
        if kind == "downloads":
            name = path.name
            if not Path(name).suffix:
                with path.open("rb") as handle:
                    if handle.read(4) == b"%PDF":
                        name += ".pdf"
            rel = "assets/downloads/" + name
        else:
            key = str(path)
            name = self.asset_names.get(key)
            if name is None:
                # Reuse one file when the same image appears under several
                # scraped URLs, instead of emitting hash-prefixed duplicates.
                digest = hashlib.sha1(path.read_bytes()).hexdigest()
                name = self.content_names.get(digest)
                if name is None:
                    original = path.name
                    base_part = original.split("@", 1)[0]
                    fmt = re.search(r"@format=(\d+w)", original)
                    if fmt:
                        name = f"{Path(base_part).stem}-{fmt.group(1)}{Path(base_part).suffix}"
                    else:
                        name = base_part
                    name = "".join(c if c.isalnum() or c in "._+() -" else "-" for c in name)
                    taken = {Path(r).name for r in self.used_assets if r.startswith("assets/images/")}
                    if name in taken:
                        # Use the content digest, not str(path): main() resolves
                        # the source to an absolute path, so hashing the path
                        # made filenames change when the checkout moved.
                        prefix = digest[:8]
                        name = f"{prefix}-{name}"
                    self.content_names[digest] = name
                self.asset_names[key] = name
            rel = "assets/images/" + name
        self.used_assets[rel] = path
        return quote(rel, safe="/+=,;!$'()~-._")

    def asset_url(self, url: str, base: str, kind: str = "images") -> str | None:
        rel = self.register_asset(url, kind)
        return base + rel if rel else None

    # ---------- link handling --------------------------------------------------

    def page_url(self, slug: str, base: str) -> str:
        return base if slug == "index" else f"{base}{slug}/"

    def rewrite_href(self, href: str, base: str) -> str | None:
        href = href.strip()
        if not href or href.startswith(("javascript:", "data:")):
            return None
        if "format=rss" in href:
            return None

        if href.startswith(("http://", "https://", "//")):
            parts = urlsplit(href if not href.startswith("//") else "https:" + href)
            host = parts.netloc.lower()
            if host in (SITE_DOMAIN, "www." + SITE_DOMAIN):
                path = unquote(parts.path).lstrip("/")
                slug = path.split("/", 1)[0]
                if not slug:
                    return base or "./"
                if slug.endswith(".html"):
                    slug = slug[:-5]
                if slug in self.pages:
                    return self.page_url(slug, base)
                return base or "./"
            return href

        if href.startswith("mailto:") or href.startswith("tel:"):
            return href
        if href.startswith("#"):
            return "#top" if href in ("#header", "#top") else href
        if href.startswith("s/"):
            return self.asset_url(href, base, "downloads")
        if self.source_file(href):
            return self.asset_url(href, base)

        path = href.split("#", 1)[0].split("?", 1)[0]
        fragment = "#top" if "#header" in href else ""
        if path in ("", "index.html", "index"):
            return (base or "./") + fragment
        slug = path[:-5] if path.endswith(".html") else path.rstrip("/")
        if slug in self.pages:
            return self.page_url(slug, base) + fragment
        return None

    # ---------- countdown -----------------------------------------------------

    @staticmethod
    def countdown_unit(name: str, label: str) -> Node:
        return Node("span", {"class": "countdown-unit"}, [
            Node("strong", {"data-countdown": name}, ["--"]),
            Node("span", {"class": "countdown-label"}, [label]),
        ])

    def countdown_node(self, node: Node) -> Node:
        """Rebuild the old Logwork widget as a self-contained live countdown."""
        raw_date = node.attrs.get("data-date", "").strip()
        label = text_of(node) or "Countdown Until Kickoff!"
        deadline = 0
        display = raw_date

        try:
            naive = datetime.strptime(raw_date, "%Y-%m-%d %H:%M")
            zone_name = node.attrs.get("data-timezone", "").strip()
            zone = ZoneInfo(zone_name) if ZoneInfo and zone_name else timezone.utc
            when = naive.replace(tzinfo=zone)
            deadline = int(when.timestamp())
            hour = when.strftime("%I").lstrip("0") or "12"
            display = (when.strftime("%A, %B ") + str(when.day)
                       + when.strftime(", %Y") + " · " + hour
                       + when.strftime(":%M %p") + " " + (when.tzname() or "ET"))
        except (ValueError, KeyError, OSError):
            pass

        return Node("section", {
            "class": "countdown",
            "data-deadline": str(deadline),
            "aria-label": label,
        }, [
            Node("h2", {}, [label]),
            Node("div", {"class": "countdown-units", "role": "timer"}, [
                self.countdown_unit("days", "days"),
                self.countdown_unit("hours", "hours"),
                self.countdown_unit("minutes", "minutes"),
                self.countdown_unit("seconds", "seconds"),
            ]),
            Node("p", {"class": "countdown-date"}, [display]),
        ])

    # ---------- DOM cleaning --------------------------------------------------

    def clean(self, nodes: list, base: str, in_gallery: bool = False) -> list:
        result: list = []
        for child in nodes:
            if isinstance(child, str):
                text = re.sub(r"\s+", " ", child)
                text = text.replace(" Alternatively, you can use the form to the right.", "")
                if text.strip():
                    result.append(text)
                continue
            if child.tag in DROP_TAGS:
                continue
            if classes(child) & DROP_CLASSES:
                continue
            if has_class(child, "sqs-html-content"):
                split = self.split_preformatted(child, base)
                if split is not None:
                    result.extend(split)
                    continue
            if has_class(child, "row") and has_class(child, "sqs-row"):
                row = self.layout_row(child, base)
                if row is not None:
                    result.extend(row)
                    continue
            if has_class(child, "col") and "sqs-col-12" in classes(child):
                col = self.clean_col(child, base)
                if col is not None:
                    result.extend(col)
                    continue
            if has_class(child, "sqs-site-style-form"):
                result.append(Node("p", {}, [
                    "Questions? Email us at ",
                    Node("a", {"href": "mailto:firstteam5549@gmail.com"}, ["firstteam5549@gmail.com"]),
                    ".",
                ]))
                continue
            if has_class(child, "countdown-timer"):
                result.append(self.countdown_node(child))
                continue

            tag = child.tag
            if tag == "img":
                node = self.clean_img(child, base)
                if node is not None:
                    result.append(node)
                continue
            if tag == "a":
                href = self.rewrite_href(child.attrs.get("href", ""), base)
                if href is None:
                    result.extend(self.clean(child.children, base, in_gallery))
                    continue
                attrs = {"href": href}
                if in_gallery and self.source_file(child.attrs.get("href", "")):
                    attrs["class"] = "gallery-item"
                elif child.attrs.get("href", "").startswith("s/"):
                    attrs["class"] = "download"
                elif has_class(child, "sqs-block-button-element") or "button" in classes(child):
                    attrs["class"] = "button"
                result.append(Node("a", attrs, self.clean(child.children, base, in_gallery)))
                continue
            if tag == "iframe":
                src = child.attrs.get("src", "")
                if not src.startswith(("https://", "http://")):
                    continue
                attrs = {"src": src, "loading": "lazy", "title": "Embedded video", "allowfullscreen": ""}
                for key in ("width", "height", "allow"):
                    if child.attrs.get(key):
                        attrs[key] = child.attrs[key]
                result.append(Node("div", {"class": "video-embed"}, [Node("iframe", attrs)]))
                continue
            if has_class(child, "sqs-gallery-container"):
                items = self.clean(child.children, base, True)
                # Some scraped galleries repeat the same photo.  Keep one
                # instance per resolved image so the rendered grid has no dupes.
                seen: set[str] = set()
                unique: list = []
                for item in items:
                    if isinstance(item, Node):
                        img = item if item.tag == "img" else next(descendants(item, "img"), None)
                        src = img.attrs.get("src") if img is not None else None
                        if src:
                            if src in seen:
                                continue
                            seen.add(src)
                    unique.append(item)
                label = self.page_heading or "Team 5549"
                for index, item in enumerate(unique, 1):
                    if not isinstance(item, Node):
                        continue
                    img = item if item.tag == "img" else next(descendants(item, "img"), None)
                    if img is not None:
                        img.attrs["alt"] = f"{label} gallery photo {index} of {len(unique)}"
                result.append(Node("div", {"class": "gallery"}, unique))
                continue
            if tag == "figure":
                caption = next(descendants(child, "figcaption"), None)
                caption_text = text_of(caption) if caption is not None else ""
                if caption_text:
                    for image in descendants(child, "img"):
                        image.attrs["alt"] = caption_text
            if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
                heading_text = text_of(child)
                if heading_text:
                    self.current_heading = heading_text
            if tag in KEEP_TAGS:
                cleaned = self.clean(child.children, base, in_gallery)
                if tag in ("figcaption", "p", "h1", "h2", "h3", "h4", "h5", "h6") and not cleaned:
                    continue
                result.append(Node(tag, {}, cleaned))
                continue
            # Every other div/span in a Squarespace layout is scaffolding: unwrap it.
            result.extend(self.clean(child.children, base, in_gallery))
        return result

    def clean_img(self, node: Node, base: str) -> Node | None:
        url = node.attrs.get("src") or node.attrs.get("data-src") or node.attrs.get("data-image", "")
        src = self.asset_url(url, base) if url else None
        if src is None:
            return None
        alt = node.attrs.get("alt", "").strip()
        if self.looks_like_filename(alt):
            context = self.current_heading or self.page_heading or "Team 5549"
            if context.lower().startswith(("and ", "the ", "a ", "an ", "our ")):
                context = self.page_heading or context
            alt = ("Team 5549 photo" if context == "Team 5549"
                   else f"Photo from the {context} section")
        attrs = {"src": src, "loading": "lazy", "alt": alt}
        for attr in ("width", "height"):
            if node.attrs.get(attr, "").replace(".", "", 1).isdigit():
                attrs[attr] = node.attrs[attr]
        if not ({"width", "height"} <= attrs.keys()):
            dimensions = node.attrs.get("data-image-dimensions", "")
            match = re.match(r"(\d+)x(\d+)", dimensions)
            if match:
                attrs.setdefault("width", match.group(1))
                attrs.setdefault("height", match.group(2))
        return Node("img", attrs)

    # ---------- original two-column layouts -----------------------------------

    @staticmethod
    def columns_node(groups: list[list], count: int | None = None) -> Node:
        css = "columns" if count in (None, 2) else f"columns columns-{count}"
        return Node("div", {"class": css},
                    [Node("div", {"class": "column"}, group) for group in groups])

    @staticmethod
    def is_float_block(node: Node) -> bool:
        names = classes(node)
        return ({"float-left", "float-right"} & names) and any(
            name.startswith("sqs-col-") for name in names
        )

    def layout_row(self, node: Node, base: str) -> list | None:
        """Turn a real Squarespace grid row into a responsive CSS grid row."""
        if not (has_class(node, "row") and has_class(node, "sqs-row")):
            return None
        cols = [c for c in node.children
                if isinstance(c, Node) and has_class(c, "col")]
        if not 2 <= len(cols) <= 4:
            return None
        if any(find_class(col, "sqs-gallery-container") for col in cols):
            return None
        groups = [self.clean(col.children, base) for col in cols]
        if not all(groups):
            return None
        return [self.columns_node(groups, len(cols))]

    def clean_col(self, node: Node, base: str) -> list | None:
        """Rebuild the floated half-width blocks used by newer leadership pages."""
        if not (has_class(node, "col") and "sqs-col-12" in classes(node)):
            return None
        children = [c for c in node.children if isinstance(c, Node)]
        if not any(self.is_float_block(child) for child in children):
            return None

        result: list = []
        left: list = []
        right: list = []
        floating = False

        def flush() -> None:
            nonlocal left, right, floating
            if left or right:
                if left and right:
                    result.append(self.columns_node([left, right]))
                else:
                    result.extend(left or right)
                left, right = [], []
            floating = False

        for child in children:
            row = self.layout_row(child, base)
            if row is not None:
                flush()
                result.extend(row)
                continue
            cleaned = self.clean([child], base)
            if self.is_float_block(child):
                floating = True
                (right if "float-right" in classes(child) else left).extend(cleaned)
            elif floating:
                left.extend(cleaned)
            else:
                result.extend(cleaned)
        flush()
        return result

    def split_preformatted(self, node: Node, base: str) -> list | None:
        """Recover two columns from text where spacing was the only column marker.

        Several older leadership pages have one text block with left/right text
        padded apart by long runs of spaces.  Squarespace honoured that spacing
        via ``white-space: pre-wrap``; here it becomes a real two-column grid.
        """
        if not has_class(node, "sqs-html-content"):
            return None
        preamble: list = []
        left: list = []
        right: list = []
        split_count = 0

        for child in node.children:
            if not isinstance(child, Node):
                continue
            if child.tag in KEEP_TAGS and not any(
                isinstance(c, Node) for c in child.children
            ):
                parts = split_wide_gap(raw_text(child))
                if parts:
                    left.append(Node(child.tag, {}, [parts[0]]))
                    right.append(Node(child.tag, {}, [parts[1]]))
                    split_count += 1
                    continue
                if split_count:
                    left.append(Node(child.tag, {}, [text_of(child)]))
                    continue
            cleaned = self.clean([child], base)
            if cleaned:
                preamble.extend(cleaned)

        if split_count < 2:
            return None
        return preamble + [self.columns_node([left, right])]

    # ---------- page sections -------------------------------------------------

    def hero(self, root: Node, base: str) -> list:
        banner = find_class(root, "banner-thumbnail-wrapper")
        if banner is None:
            return []
        children: list = []
        has_image = False
        img = next((n for n in descendants(banner, "img")
                    if n.attrs.get("data-src") or n.attrs.get("src")), None)
        if img is not None:
            node = self.clean_img(img, base)
            if node is not None:
                node.attrs.pop("loading", None)
                children.append(node)
                has_image = True
        description = find_class(banner, "desc-wrapper")
        if description is not None:
            text_nodes = self.clean(description.children, base)
            roles = ("welcome", "banner-title", "banner-subtitle")
            index = 0
            for node in text_nodes:
                if isinstance(node, Node) and node.tag == "p":
                    role = roles[min(index, len(roles) - 1)]
                    node.attrs["class"] = role
                    if role == "banner-title":
                        node.tag = "h1"
                    index += 1
            children.append(Node("div", {"class": "hero-text"}, text_nodes))
        if not children:
            return []
        css_class = "hero" if has_image else "hero no-image"
        return [Node("section", {"class": css_class, "id": "hero"}, children)]

    def content(self, root: Node, base: str) -> list:
        container = find_id(root, "content") or root
        articles = [n for n in walk(container)
                    if n.tag == "article" and has_class(n, "entry")]
        if articles:
            result: list = []
            for article in articles:
                heading = find_class(article, "entry-title")
                date = next((n for n in descendants(article, "time")
                             if n.attrs.get("datetime")), None)
                body = find_class(article, "entry-content") or find_class(article, "e-content")
                post: list = []
                if heading is not None:
                    post.append(Node("h2", {}, [text_of(heading)]))
                if date is not None:
                    post.append(Node("p", {"class": "post-date"}, [date.attrs["datetime"]]))
                if body is not None:
                    post.extend(self.clean(body.children, base))
                result.append(Node("article", {"class": "post"}, post))
            return result
        return self.clean(container.children, base)

    # ---------- navigation ----------------------------------------------------

    def parse_nav(self, container: Node | None, base: str = "") -> list:
        if container is None:
            return []
        items: list = []
        for child in container.children:
            if not isinstance(child, Node):
                continue
            if has_class(child, "folder"):
                toggle = find_class(child, "folder-toggle")
                subnav = find_class(child, "subnav")
                if toggle is not None:
                    items.append(("folder", text_of(toggle), self.parse_nav(subnav, base)))
            elif has_class(child, "collection"):
                link = next(descendants(child, "a"), None)
                if link is not None:
                    href = self.rewrite_href(link.attrs.get("href", ""), base)
                    if href:
                        items.append(("link", text_of(link), href))
        return items

    def render_nav(self, items: list, current: str, base: str) -> list:
        out: list = []
        for kind, label, value in items:
            if kind == "folder":
                summary = Node("summary", {}, [label])
                out.append(Node("li", {}, [Node("details", {}, [summary,
                             Node("ul", {}, self.render_nav(value, current, base))])]))
            else:
                href = (base or "./") if value == "./" else base + value
                attrs = {"href": href}
                current_url = self.page_url(current, base)
                if (href.replace("./", "").strip("/")
                        == current_url.replace("./", "").strip("/")):
                    attrs["aria-current"] = "page"
                out.append(Node("li", {}, [Node("a", attrs, [label])]))
        return out

    # ---------- rendering -----------------------------------------------------

    @staticmethod
    def render(nodes: list) -> str:
        def one(node: Node) -> str:
            if node.tag == "img" and "alt" not in node.attrs:
                node.attrs["alt"] = ""
            attrs = "".join(
                f' {k}="{html.escape(v, quote=True)}"'
                if v or k == "alt" else f" {k}"
                for k, v in node.attrs.items()
            )
            if node.tag in VOID_TAGS:
                return f"<{node.tag}{attrs}>"
            return f"<{node.tag}{attrs}>{''.join(one(c) if isinstance(c, Node) else html.escape(c) for c in node.children)}</{node.tag}>"

        return "".join(one(n) if isinstance(n, Node) else html.escape(n) for n in nodes)

    @staticmethod
    def make_page_heading(title: str, slug: str) -> str:
        heading = re.sub(r"\s*[—–-]\s*Team 5549\s*$", "", title).strip()
        if not heading:
            heading = title if slug == "index" else slug.replace("-", " ").title()
        return heading

    @staticmethod
    def looks_like_filename(alt: str) -> bool:
        value = alt.strip()
        if not value:
            return True
        lower = value.lower()
        if re.search(r"\.(jpe?g|png|gif|webp|ico|bmp)$", lower):
            return True
        if re.match(r"^(img|dsc|file|image|screenshot|annotation|download|screen[ _-]?shot)[ _\d(]", lower):
            return True
        return bool(re.fullmatch(r"[\d\W_]+", value))

    @staticmethod
    def shorten(text: str, limit: int = 155) -> str:
        text = re.sub(r"\s+", " ", text).strip().rstrip(".,;:")
        if len(text) <= limit:
            return text
        return text[:limit].rsplit(" ", 1)[0].rstrip(".,;:") + "…"

    @classmethod
    def ensure_heading(cls, nodes: list, heading: str) -> None:
        """Give every page one h1, without breaking the existing hierarchy."""
        headings = [n for n in all_nodes(nodes)
                    if n.tag in ("h1", "h2", "h3", "h4", "h5", "h6")]
        h1s = [n for n in headings if n.tag == "h1"]
        if not h1s:
            if headings and text_of(headings[0]).lower() == heading.lower():
                headings[0].tag = "h1"
            else:
                nodes.insert(0, Node("h1", {}, [heading]))
        elif headings and headings[0].tag != "h1":
            headings[0].tag = "h1"
            for node in h1s:
                node.tag = "h2"
        else:
            for node in h1s[1:]:
                node.tag = "h2"

        # Recompute after the edits above and close any skipped levels.
        headings = [n for n in all_nodes(nodes)
                    if n.tag in ("h1", "h2", "h3", "h4", "h5", "h6")]
        previous = 1
        for node in headings:
            level = int(node.tag[1])
            if level > previous + 1:
                level = previous + 1
                node.tag = f"h{level}"
            previous = level

    @classmethod
    def derive_description(cls, nodes: list, heading: str) -> str:
        for node in all_nodes(nodes):
            if node.tag in ("p", "h2", "h3"):
                text = text_of(node)
                if len(text) >= 40:
                    return cls.shorten(text)
        return cls.shorten(
            f"{heading}: photos, news, and resources from FRC Team 5549, the Gryphons.")

    def build_page(self, root: Node, slug: str, base: str) -> str:
        title_node = next(descendants(root, "title"), None)
        title = text_of(title_node) if title_node else slug.replace("-", " ").title()
        if slug == "index":
            title = "Team 5549" if not title else title
        heading = self.make_page_heading(title, slug)
        self.page_heading = heading
        self.current_heading = ""

        description = ""
        for node in walk(root):
            if node.tag == "meta" and node.attrs.get("name") == "description":
                description = node.attrs.get("content", "").strip()
                break

        hero_nodes = self.hero(root, base)
        content_nodes = self.content(root, base)
        if not any(n.tag == "h1" for n in all_nodes(hero_nodes)):
            self.ensure_heading(content_nodes, heading)
        if not description:
            description = self.derive_description(content_nodes, heading)

        logo_node = find_id(root, "logoImage")
        logo_img = next(descendants(logo_node, "img"), None) if logo_node else None
        if logo_img is not None and not self.logo_rel:
            self.logo_rel = self.register_asset(
                logo_img.attrs.get("src") or logo_img.attrs.get("data-src", "")) or ""
        favicon_node = next((n for n in walk(root)
                             if n.tag == "link" and n.attrs.get("rel") == "icon"), None)
        if favicon_node is not None and not self.favicon_rel:
            self.favicon_rel = self.register_asset(favicon_node.attrs.get("href", "")) or ""

        icon = base + (self.logo_rel or self.favicon_rel) if (self.logo_rel or self.favicon_rel) else ""
        brand_children: list = []
        if icon:
            brand_children.append(Node("img", {"src": icon, "alt": "", "width": "44", "height": "44"}))
        brand_children.append(Node("span", {}, [
            "Gryphon Robotics",
            Node("span", {}, ["FRC Team 5549"]),
        ]))

        head = [
            '<!doctype html>', '<html lang="en">', '<head>',
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            f"<title>{html.escape(title)}</title>",
        ]
        if description:
            head.append(f'<meta name="description" content="{html.escape(description, quote=True)}">')
        if self.favicon_rel:
            head.append(f'<link rel="icon" href="{html.escape(base + self.favicon_rel, quote=True)}">')
        head.extend([
            f'<link rel="stylesheet" href="{base}assets/css/site.css">',
            f'<script src="{base}assets/js/site.js" defer></script>',
            '</head>', '<body>',
            f'<a class="skip-link" href="#main">Skip to content</a>',
            '<header class="site-header" id="top"><div class="header-inner">',
        ])
        nav_items = self.render_nav(self.nav, slug, base)
        head.extend([
            self.render([Node("a", {"class": "brand", "href": base or "./"}, brand_children)]),
            '<button class="nav-toggle" type="button" aria-label="Toggle main menu" '
            'aria-expanded="false" aria-controls="site-nav">Menu</button>',
            '<nav class="site-nav" id="site-nav" aria-label="Main navigation">',
            self.render([Node("ul", {}, nav_items)]),
            '</nav></div></header>',
            '<main id="main" tabindex="-1">',
        ])
        head.append(self.render(hero_nodes))
        head.append('<div class="page-content">')
        content_html = self.render(content_nodes)
        if not re.search(r"<img\b|<iframe\b|<p>[^<\s]", content_html):
            content_html += "<p>More photos coming soon.</p>"
        head.append(content_html)
        head.extend([
            '</div></main>',
            '<footer class="site-footer"><div class="footer-inner">',
            '<span>Gryphon Robotics &middot; George C. Marshall High School</span>',
            '<span>Fairfax County Public Schools is a tax-exempt, nonprofit organization &middot; '
            '<a href="mailto:firstteam5549@gmail.com">Contact us</a></span>',
            '</div></footer>',
            '</body></html>',
        ])
        return "\n".join(head) + "\n"

    # ---------- driver --------------------------------------------------------

    def convert(self, prune_source: bool = False) -> None:
        html_files = sorted(
            p for p in self.source.glob("*.html")
            if "?" not in p.name and "@" not in p.name
        )
        self.pages = [p.stem for p in html_files]
        print(f"[pages] {len(self.pages)} pages found in {self.source}")

        # First pass: home page captures the shared navigation.
        parsed: dict[str, Node] = {}
        for path in html_files:
            parser = DOMParser()
            parser.feed(path.read_text(encoding="utf-8", errors="ignore"))
            parsed[path.stem] = parser.root

        home = parsed.get("index")
        if home is not None:
            self.nav = self.parse_nav(find_id(home, "mainNavigation"))
            print(f"[nav] {len(self.nav)} top-level items")

        for slug, root in parsed.items():
            base = "" if slug == "index" else "../"
            target = self.output / ("" if slug == "index" else slug) / "index.html"
            page = self.build_page(root, slug, base)
            print(f"[write] {target.relative_to(self.output)} ({len(page):,} bytes)")
            if not self.dry_run:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(page, encoding="utf-8")

        if not self.dry_run:
            # Regeneration in place should not leave behind assets that are no
            # longer referenced (for example, old duplicate image variants).
            for sub in ("images", "downloads"):
                folder = self.output / "assets" / sub
                if folder.is_dir():
                    for stale in folder.iterdir():
                        if stale.is_file():
                            stale.unlink()
            for rel, src in sorted(self.used_assets.items()):
                dst = self.output / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                if not dst.exists() or dst.stat().st_size != src.stat().st_size:
                    shutil.copy2(src, dst)
            # Keep the explicit <link rel="icon"> for base-path portability, but
            # also answer tools/browsers that probe the implicit /favicon.ico URL.
            if self.favicon_rel:
                icon = self.output / self.favicon_rel
                if icon.is_file():
                    shutil.copy2(icon, self.output / "favicon.ico")
                    print("[favicon] favicon.ico")
            (self.output / "assets/css").mkdir(parents=True, exist_ok=True)
            (self.output / "assets/js").mkdir(parents=True, exist_ok=True)
            (self.output / "assets/css/site.css").write_text(SITE_CSS, encoding="utf-8")
            (self.output / "assets/js/site.js").write_text(SITE_JS, encoding="utf-8")
            (self.output / ".nojekyll").touch()

        print(f"[assets] {len(self.used_assets)} files -> assets/")
        if self.missing:
            print(f"[warning] {len(self.missing)} referenced files were not in the scrape:")
            for ref in sorted(self.missing)[:20]:
                print(f"  - {ref}")

        if prune_source and not self.dry_run:
            for name in SCRAPE_DIRS:
                folder = self.output / name
                if folder.is_dir():
                    print(f"[prune] {name}/")
                    shutil.rmtree(folder)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", default=SITE_DOMAIN,
                        help="Directory with the scraped Squarespace HTML (default: %(default)s)")
    parser.add_argument("--output", default=".", help="Site output root (default: %(default)s)")
    parser.add_argument("--dry-run", action="store_true", help="Report without writing files")
    parser.add_argument("--prune-source", action="store_true",
                        help="Delete the raw scraped directories after conversion")
    parser.add_argument("-v", "--verbose", action="store_true", help="Extra diagnostics")
    args = parser.parse_args()

    source = Path(args.source).resolve()
    output = Path(args.output).resolve()
    if not source.is_dir():
        sys.exit(f"Source directory not found: {source}")

    converter = Converter(source, output, args.verbose)
    converter.dry_run = args.dry_run
    converter.convert(prune_source=args.prune_source)


if __name__ == "__main__":
    main()
