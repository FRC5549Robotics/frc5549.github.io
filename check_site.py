#!/usr/bin/env python3
"""Validate the hand-maintained static site.

Run from anywhere with: python3 /path/to/check_site.py
Uses only the Python standard library.
"""

from __future__ import annotations

import argparse
import calendar
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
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
PLACEHOLDER_RE = re.compile(r"\(\s*(?:insert|todo|fixme|placeholder|lorem)\b", re.I)
DEADLINE_RE = re.compile(r'data-deadline="(\d+)"')
DATE_TEXT_RE = re.compile(
    r"(?P<dow>Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday), "
    r"(?P<month>January|February|March|April|May|June|July|August|September|October|November|December) "
    r"(?P<day>\d{1,2}), (?P<year>\d{4})\s*\u00b7\s*(?P<hour>\d{1,2}):(?P<min>\d{2}) "
    r"(?P<ampm>AM|PM) (?P<tz>EST|EDT)")
BIG_IMAGE_BYTES = 500_000
BIG_PDF_BYTES = 5_000_000
WORD_CHAR = re.compile(r"[A-Za-z0-9]")
CLOSE_TAG = re.compile(r"</[a-z]+>")
OPEN_TAG = re.compile(r"<[^>]+>")
ANCHOR = re.compile(r"<a\b[^>]*>.*?</a>", re.S)


def _first_text_char(text: str) -> str:
    """First character of the first text run, skipping leading opening tags.
    Stops at a closing tag: text after </li> etc. belongs to another element."""
    pos = 0
    while pos < len(text):
        if text[pos] != "<":
            break
        if text[pos:pos + 2] == "</":
            break
        opening = OPEN_TAG.match(text, pos)
        if opening:
            pos = opening.end()
        else:
            break
    return text[pos] if pos < len(text) else ""


def _last_text_char(text: str) -> str:
    """Last character of the last text run, skipping trailing tags."""
    pos = len(text)
    moved = True
    while moved:
        moved = False
        for closing in CLOSE_TAG.finditer(text):
            if closing.end() == pos:
                pos = closing.start()
                moved = True
                break
    return text[pos - 1] if pos > 0 else ""


def adjacent_link_words(html_text: str) -> list[str]:
    """Find word characters touching an anchor with no whitespace between,
    looking through intervening inline tags (e.g. here</strong></a><strong>to)."""
    issues = []
    for match in ANCHOR.finditer(html_text):
        inner = match.group(0)
        body = inner[inner.index(">") + 1:-len("</a>")]
        before = html_text[:match.start()]
        after = html_text[match.end():]
        for left, right, boundary in (
            (_last_text_char(before), _first_text_char(body), "<a>"),
            (_last_text_char(body), _first_text_char(after), "</a>"),
        ):
            if left and right and WORD_CHAR.match(left) and WORD_CHAR.match(right):
                issues.append(f"words touch link at {boundary}: "
                              f"...{left}{right}...")
    return issues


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
    warnings: list[str] = []
    pages = sorted([root / "index.html", *root.glob("*/index.html"),
                    *root.glob("*/*/index.html"), root / "404.html"])
    pages = [page for page in pages if page.is_file()]
    local_refs = 0

    def fail(page: Path, message: str) -> None:
        errors.append(f"{page.relative_to(root)}: {message}")

    def warn(page: Path, message: str) -> None:
        warnings.append(f"{page.relative_to(root)}: {message}")

    if not (root / "404.html").is_file():
        errors.append("404.html: missing custom not-found page")

    for page in pages:
        html = page.read_text(encoding="utf-8", errors="replace")
        parser = PageParser()
        parser.feed(html)
        parser.finish()

        if PLACEHOLDER_RE.search(html):
            fail(page, "placeholder text found ((insert...)/(TODO)/(lorem)...)")

        for issue in adjacent_link_words(html):
            fail(page, issue)

        deadline = DEADLINE_RE.search(html)
        date_text = DATE_TEXT_RE.search(html)
        if deadline and date_text:
            group = date_text.groupdict()
            try:
                from zoneinfo import ZoneInfo
                local = datetime.fromtimestamp(int(deadline.group(1)),
                                               ZoneInfo("America/New_York"))
                zone_name = "EDT" if local.dst() else "EST"
            except ImportError:
                # No zoneinfo (Python < 3.9): fall back to fixed EST (UTC-5),
                # which is correct for the January/February kickoff dates.
                if group["tz"] != "EST":
                    continue  # cannot verify an EDT date without a tz database
                local = datetime.utcfromtimestamp(int(deadline.group(1))) \
                    - timedelta(hours=5)
                zone_name = "EST"
            hour = local.hour % 12 or 12
            matches = (group["dow"] == calendar.day_name[local.weekday()]
                       and group["month"] == calendar.month_name[local.month]
                       and int(group["day"]) == local.day
                       and int(group["year"]) == local.year
                       and int(group["hour"]) == hour
                       and int(group["min"]) == local.minute
                       and group["ampm"] == ("AM" if local.hour < 12 else "PM")
                       and group["tz"] == zone_name)
            if not matches:
                fail(page, "countdown-date text does not match data-deadline timestamp")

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

    assets = root / "assets"
    if assets.is_dir():
        for path in sorted(assets.rglob("*")):
            if not path.is_file():
                continue
            suffix = path.suffix.lower()
            size = path.stat().st_size
            if suffix in {".jpg", ".jpeg", ".png", ".gif", ".bmp"} and size > BIG_IMAGE_BYTES:
                warn(path, f"image is {size / 1_000_000:.1f} MB (consider resizing/compressing)")
            elif suffix == ".pdf" and size > BIG_PDF_BYTES:
                warn(path, f"PDF is {size / 1_000_000:.1f} MB (consider compressing)")

    js_path = root / "assets/js/site.js"
    runner = shutil.which("node") or shutil.which("nodejs")
    if js_path.is_file() and runner:
        result = subprocess.run([runner, "--check", str(js_path)],
                                capture_output=True, text=True, check=False)
        if result.returncode:
            detail = result.stderr.strip().splitlines()[0] if result.stderr.strip() else "syntax error"
            fail(js_path, detail)

    for warning in warnings:
        print(f"WARN: {warning}")
    if len(warnings) > 20:
        print(f"  ... and {len(warnings) - 20} more warnings")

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
