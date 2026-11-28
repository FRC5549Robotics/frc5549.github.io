#!/usr/bin/env python3
"""Migrate a scraped Squarespace mirror in ~/frc5549 to a GitHub Pages layout."""

from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path
from urllib.parse import unquote

DOMAIN_DIR_MAP = {
    "images.squarespace-cdn.com": "assets/images",
    "static1.squarespace.com": "assets/static1",
    "definitions.sqspcdn.com": "assets/sqspcdn",
    "file.squarespace-cdn.com": "assets/files",
}

SCRAPED_HTML_DIR = "frc5549.squarespace.com"


def strip_squarespace_runtime_scripts(html: str) -> str:
  # Remove external scripts pointing to Squarespace's runtime/CDN domains
  html = re.sub(
      r'<script\b[^>]*\bsrc=["\']https?://(?:[\w-]+\.)?(?:squarespace\.com|sqspcdn\.com)/[^"\']*["\'][^>]*>\s*</script>',
      "",
      html,
      flags=re.IGNORECASE,
  )
  # Remove inline Squarespace static-context / loader config blocks if present
  html = re.sub(
      r'<script\b[^>]*(?:data-name=["\']static-context["\']|id=["\']squarespace-static-context["\'])[^>]*>.*?</script>',
      "",
      html,
      flags=re.DOTALL | re.IGNORECASE,
  )
  return html


def normalize_prefix(base_path: str) -> str:
  """Return '' for root or '/<repo-name>' for project subpaths."""
  cleaned = base_path.strip().strip("/")
  return f"/{cleaned}" if cleaned else ""


def move_domain_assets(root: Path, dry_run: bool) -> None:
  """Move scraped domain directories into assets/* without overwriting newer files."""
  for src_name, dst_rel in DOMAIN_DIR_MAP.items():
    src_dir = root / src_name
    dst_dir = root / dst_rel
    if not src_dir.is_dir():
      continue

    print(f"[dir] {src_name}/ -> {dst_rel}/")
    for item in src_dir.rglob("*"):
      if item.is_dir():
        continue
      rel_part = item.relative_to(src_dir)
      target = dst_dir / rel_part
      if target.exists():
        continue
      if not dry_run:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(item), str(target))


def move_html_files(root: Path, dry_run: bool) -> None:
  """Move HTML files from frc5549.squarespace.com/ to repository root."""
  src_html_dir = root / SCRAPED_HTML_DIR
  if not src_html_dir.is_dir():
    return

  print(f"[html] Moving *.html from {SCRAPED_HTML_DIR}/ -> ./")
  for html_file in src_html_dir.rglob("*.html"):
    rel_part = html_file.relative_to(src_html_dir)
    target = root / rel_part
    if target.exists():
      print(f"  [skip existing] {rel_part}")
      continue
    if not dry_run:
      target.parent.mkdir(parents=True, exist_ok=True)
      shutil.move(str(html_file), str(target))


def clean_empty_scraped_dirs(root: Path, dry_run: bool) -> None:
  """Remove leftover empty directories from the scraped mirror."""
  for name in [SCRAPED_HTML_DIR, *DOMAIN_DIR_MAP.keys()]:
    d = root / name
    if not d.exists():
      continue
    for sub in sorted(d.rglob("*"), reverse=True):
      if sub.is_dir() and not any(sub.iterdir()):
        if not dry_run:
          sub.rmdir()
    if d.is_dir() and not any(d.iterdir()):
      print(f"[cleanup] Removing empty {name}/")
      if not dry_run:
        d.rmdir()


def rewrite_html_content(
    html: str,
    root: Path,
    prefix: str,
    strip_at_suffixes: bool,
) -> tuple[str, list[str]]:
  """Rewrite scraped paths and report potential local broken references."""
  broken_refs: list[str] = []

  # 1. Rewrite scraped relative and full Squarespace URLs to target prefix
  domain_re_parts = [
      (re.escape("images.squarespace-cdn.com"), "assets/images"),
      (re.escape("static1.squarespace.com"), "assets/static1"),
      (re.escape("definitions.sqspcdn.com"), "assets/sqspcdn"),
      (re.escape("file.squarespace-cdn.com"), "assets/files"),
  ]
  for dom_pat, asset_sub in domain_re_parts:
    html = re.sub(
        rf"(?:\.\./|https?://){dom_pat}/",
        f"{prefix}/{asset_sub}/",
        html,
    )

  # Rewrite links pointing to frc5549.squarespace.com/page.html -> /page.html
  html = re.sub(
      r"(?:\.\./|https?://)(?:www\.)?frc5549\.squarespace\.com/?",
      f"{prefix}/",
      html,
  )

  # 2. Upgrade http:// squarespace URLs in meta/schema/etc. to https://
  html = re.sub(
      r"http://((?:[\w-]+\.)?squarespace(?:-cdn)?\.com|definitions\.sqspcdn\.com)",
      r"https://\1",
      html,
  )

  # 3. Strip Squarespace runtime scripts that cause CORS/loader errors offline
  html = strip_squarespace_runtime_scripts(html)

  # 4. Optionally strip @format=... or @nocustom=... suffixes in src/href
  def maybe_strip_attr(match: re.Match[str]) -> str:
    attr_prefix, url_val, suffix_part, quote = (
        match.group(1),
        match.group(2),
        match.group(3),
        match.group(4),
    )
    candidate_url = url_val
    local_candidate = url_to_local_path(candidate_url, root, prefix)
    if strip_at_suffixes and (
        local_candidate is None or local_candidate.exists()
    ):
      return f"{attr_prefix}{candidate_url}{quote}"
    return match.group(0)

  html = re.sub(
      r'((?:src|href)=["\'])([^"\']+?)(@[^"\'?#]+)(["\'])',
      maybe_strip_attr,
      html,
  )

  # 5. Audit local root-relative src/href references for missing files
  for attr_match in re.finditer(r'(?:src|href)=["\']([^"\'#?]+)["\']', html):
    ref = attr_match.group(1)
    if ref.startswith(("http://", "https://", "data:", "mailto:", "tel:", "#")):
      continue
    local_path = url_to_local_path(ref, root, prefix)
    if local_path is not None and not local_path.exists():
      broken_refs.append(ref)

  return html, broken_refs


def url_to_local_path(ref: str, root: Path, prefix: str) -> Path | None:
  """Map a site-relative URL back to a local filesystem path under root."""
  clean_ref = unquote(ref.split("?", 1)[0].split("#", 1)[0])
  if prefix and clean_ref.startswith(prefix + "/"):
    clean_ref = clean_ref[len(prefix) + 1 :]
  elif clean_ref.startswith("/"):
    clean_ref = clean_ref[1:]
  else:
    return None

  if not clean_ref:
    return root / "index.html"
  return root / clean_ref


def main() -> None:
  parser = argparse.ArgumentParser(
      description="Migrate scraped Squarespace files to GitHub Pages structure."
  )
  parser.add_argument(
      "--root",
      default=".",
      help="Path to the ~/frc5549 project directory (default: .)",
  )
  parser.add_argument(
      "--base-path",
      default="",
      help=(
          "Subpath if hosted at username.github.io/repo-name (e.g. 'frc5549'). "
          "Leave empty for custom domain or username.github.io."
      ),
  )
  parser.add_argument(
      "--keep-at-suffixes",
      action="store_true",
      help="Keep @format=... / @nocustom=... suffixes in HTML attributes.",
  )
  parser.add_argument(
      "--dry-run",
      action="store_true",
      help="Preview actions without modifying files on disk.",
  )
  args = parser.parse_args()

  root = Path(args.root).resolve()
  prefix = normalize_prefix(args.base_path)
  strip_at = not args.keep_at_suffixes

  print(f"Target root: {root}")
  print(f"Path prefix: '{prefix or '/'}' | Dry run: {args.dry_run}\n")

  move_domain_assets(root, args.dry_run)
  move_html_files(root, args.dry_run)
  clean_empty_scraped_dirs(root, args.dry_run)

  nojekyll = root / ".nojekyll"
  if not nojekyll.exists():
    print("[pages] Creating .nojekyll")
    if not args.dry_run:
      nojekyll.write_text("", encoding="utf-8")

  all_broken: dict[str, list[str]] = {}
  html_files = sorted(root.rglob("*.html"))
  print(f"\n[rewrite] Processing {len(html_files)} HTML file(s)...")

  for html_file in html_files:
    original = html_file.read_text(encoding="utf-8", errors="ignore")
    updated, broken = rewrite_html_content(original, root, prefix, strip_at)
    if updated != original:
      print(f"  updated: {html_file.relative_to(root)}")
      if not args.dry_run:
        html_file.write_text(updated, encoding="utf-8")
    if broken:
      all_broken[str(html_file.relative_to(root))] = sorted(set(broken))

  if all_broken:
    print("\n[warning] Missing local files referenced in HTML:")
    for page, refs in all_broken.items():
      print(f"  {page}:")
      for r in refs[:15]:
        print(f"    - {r}")
      if len(refs) > 15:
        print(f"    ... and {len(refs) - 15} more")
  else:
    print("\n[ok] No missing local asset/page references detected.")


if __name__ == "__main__":
  main()
