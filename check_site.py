#!/usr/bin/env python3
"""Validate the hand-maintained static site.

Run from anywhere with: python3 /path/to/check_site.py
Uses only the Python standard library.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr",
}
HEADING_LEVELS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
RUNTIME_MARKERS = ("squarespace", "sqs-", "logwork")
EXTERNAL_PREFIXES = ("http://", "https://", "//", "mailto:", "tel:", "data:", "#")
FILENAME_ALT = re.compile(r"\.(jpe?g|png|gif|webp|ico|bmp)$", re.I)
GENERIC_IFRAME_TITLES = {"embedded video", "video", "iframe"}


class PageParser(HTMLParser):
    """Collect just enough structure to check a generated page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.open_tags: list[tuple[str, dict[str, str]]] = []
        self.unbalanced: list[str] = []
        self.headings: list[int] = []
        self.ids: list[str] = []
        self.images: list[tuple[dict[str, str], bool]] = []
        self.iframes: list[dict[str, str]] = []
        self.links: list[dict[str, str]] = []
        self.aria_current: list[dict[str, str]] = []
        self.descriptions = 0

    @staticmethod
    def attrs(raw: list[tuple[str, str | None]]) -> dict[str, str]:
        return {key: value or "" for key, value in raw}

    def handle_starttag(self, tag: str, raw_attrs: list[tuple[str, str | None]]) -> None:
        attrs = self.attrs(raw_attrs)

        if tag in VOID_TAGS:
            if tag == "img":
                decorative = any(
                    "brand" in parent_attrs.get("class", "").split()
                    for _, parent_attrs in self.open_tags
                )
                self.images.append((attrs, decorative))
            elif tag == "iframe":
                self.iframes.append(attrs)
            if tag == "meta" and attrs.get("name", "").lower() == "description":
                self.descriptions += 1
            return

        self.open_tags.append((tag, attrs))
        if tag in HEADING_LEVELS:
            self.headings.append(HEADING_LEVELS[tag])
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if tag == "a":
            self.links.append(attrs)
        if attrs.get("aria-current") == "page":
            self.aria_current.append(attrs)
        if tag == "meta" and attrs.get("name", "").lower() == "description":
            self.descriptions += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID_TAGS:
            return
        if self.open_tags and self.open_tags[-1][0] == tag:
            self.open_tags.pop()
            return
        self.unbalanced.append(tag)
        for index in range(len(self.open_tags) - 1, -1, -1):
            if self.open_tags[index][0] == tag:
                del self.open_tags[index:]
                break

    def finish(self) -> None:
        if self.open_tags:
            self.unbalanced.extend(f"unclosed <{tag}>" for tag, _ in self.open_tags)


def parse_color(value: str) -> tuple[int, int, int]:
    value = value.strip().lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def contrast_with_white(color: str) -> float:
    channels = []
    for channel in parse_color(color):
        scaled = channel / 255
        channels.append(scaled / 12.92 if scaled <= 0.04045
                        else ((scaled + 0.055) / 1.055) ** 2.4)
    luminance = 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
    return (1.05) / (luminance + 0.05)


def check(root: Path) -> int:
    errors: list[str] = []
    pages = sorted([root / "index.html", *root.glob("*/index.html"), root / "404.html"])
    pages = [page for page in pages if page.is_file()]
    local_refs = 0

    def fail(page: Path, message: str) -> None:
        errors.append(f"{page.relative_to(root)}: {message}")

    if not (root / "404.html").is_file():
        errors.append("404.html: missing custom not-found page")

    for page in pages:
        html = page.read_text(encoding="utf-8", errors="replace")
        parser = PageParser()
        parser.feed(html)
        parser.finish()

        if parser.unbalanced:
            fail(page, f"unbalanced HTML: {', '.join(parser.unbalanced[:5])}")
        if parser.headings.count(1) != 1:
            fail(page, f"expected exactly one h1, found {parser.headings.count(1)}")
        elif parser.headings[0] != 1:
            fail(page, "first heading is not h1")
        for previous, current in zip(parser.headings, parser.headings[1:]):
            if current > previous + 1:
                fail(page, f"heading level jumps from h{previous} to h{current}")
        if parser.descriptions != 1:
            fail(page, f"expected exactly one meta description, found {parser.descriptions}")
        if len(parser.ids) != len(set(parser.ids)):
            fail(page, "duplicate id attribute")
        if page.name != "404.html" and len(parser.aria_current) != 1:
            fail(page, f"expected one aria-current nav link, found {len(parser.aria_current)}")

        for attrs, decorative in parser.images:
            if decorative:
                continue
            alt = attrs.get("alt", "").strip()
            if not alt:
                fail(page, "content image has empty or missing alt")
            elif FILENAME_ALT.search(alt):
                fail(page, f"content image uses filename as alt: {alt}")

        for attrs in parser.iframes:
            title = attrs.get("title", "").strip()
            if not title or title.lower() in GENERIC_IFRAME_TITLES:
                fail(page, f"iframe has generic title: {title or '(missing)'}")
            if "youtube.com/embed" in attrs.get("src", ""):
                fail(page, "YouTube embed should use youtube-nocookie.com")

        for attrs in parser.links:
            if attrs.get("href", "").startswith("http://"):
                fail(page, f"insecure external link: {attrs['href']}")

        for match in re.finditer(r'(?:src|href)=["\']([^"\']+)["\']', html):
            ref = match.group(1)
            if ref.startswith(EXTERNAL_PREFIXES):
                continue
            clean = unquote(ref.split("#", 1)[0].split("?", 1)[0])
            if not clean:
                continue
            local_refs += 1
            if not (page.parent / clean).resolve().exists():
                fail(page, f"broken local reference: {ref}")

    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in {".html", ".css", ".js"}:
            continue
        if ".git" in path.parts:
            continue
        lowered = path.read_text(encoding="utf-8", errors="replace").lower()
        for marker in RUNTIME_MARKERS:
            if marker in lowered:
                fail(path, f"runtime marker found: {marker}")

    css_path = root / "assets/css/site.css"
    if css_path.is_file():
        css = css_path.read_text(encoding="utf-8")
        for variable in ("--green", "--green-dark"):
            match = re.search(re.escape(variable) + r"\s*:\s*(#[0-9a-fA-F]{6})", css)
            if not match:
                fail(css_path, f"missing {variable}")
            elif contrast_with_white(match.group(1)) < 4.5:
                fail(css_path, f"{variable} fails 4.5:1 contrast on white")

    js_path = root / "assets/js/site.js"
    runner = shutil.which("node") or shutil.which("nodejs")
    if js_path.is_file() and runner:
        result = subprocess.run([runner, "--check", str(js_path)],
                                capture_output=True, text=True, check=False)
        if result.returncode:
            detail = result.stderr.strip().splitlines()[0] if result.stderr.strip() else "syntax error"
            fail(js_path, detail)

    if errors:
        print(f"FAIL: {len(errors)} issue(s)")
        for error in errors[:50]:
            print(f"  - {error}")
        if len(errors) > 50:
            print(f"  ... and {len(errors) - 50} more")
        return 1

    js_note = "" if runner else " (JS syntax check skipped: no node installed)"
    print(f"OK: {len(pages)} pages, {local_refs} local references checked{js_note}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent,
                        help="Site root to validate (default: directory containing this script)")
    args = parser.parse_args()
    return check(args.root.resolve())


if __name__ == "__main__":
    sys.exit(main())
