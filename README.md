# Gryphon Robotics website

Static GitHub Pages site for FRC Team 5549, converted from the original
Squarespace scrape. No Squarespace runtime, theme assets, inline JSON, CDN
JavaScript, or build step — just HTML, CSS, a small local script, images, and
PDFs.

## What's here

- `index.html` — home page; `<slug>/index.html` — every other page
- `assets/css/site.css`, `assets/js/site.js` — styling, mobile menu, countdown
- `assets/images/`, `assets/downloads/` — only referenced, deduplicated files
- `.nojekyll` and `favicon.ico` — GitHub Pages and default-icon support
- `migrate_to_gh_pages.py` — converter, used only when changing the conversion

Layouts are responsive grids; the countdown and centered banner are local. All
links and assets are relative, so both `https://<username>.github.io/<repo>/`
and `https://<username>.github.io/` work without edits.

Generated pages already have one `<h1>`, a meta description, and non-filename
alt text — keep those when editing by hand.

## Publishing

In **Settings → Pages**, choose **Deploy from a branch**, then select
`github-pages` and `/ (root)`. Push to `github-pages`; GitHub republishes
automatically. No Jekyll or Actions workflow is needed.

- **Project site:** keep the repo name and use
  `https://<username>.github.io/<repo>/`.
- **User site:** rename the repo to `<username>.github.io`; the site moves to
  `https://<username>.github.io/` with no content changes. If the remote does
  not update, run `git remote set-url origin git@github.com:<username>/<username>.github.io.git`
  and refresh any shared links.
- **Custom domain:** set it under **Settings → Pages → Custom domain** and
  configure DNS.

## Day-to-day edits

1. `git pull`
2. Edit `index.html`, `<slug>/index.html`, or files under `assets/`.
3. Preview with `python3 -m http.server 8000` and open `http://localhost:8000/`.
4. `git add . && git commit -m "Describe the change" && git push`

Use relative paths: `assets/...` from the home page and `../assets/...` from a
page folder.

To add a page, copy an existing `<slug>/index.html`, edit it, and add the nav
link to every page — navigation is duplicated in the generated HTML.

The countdown uses the `data-deadline` timestamp in `index.html`. Update it and
the visible `<p class="countdown-date">` text together:

```bash
TZ=America/New_York date -d '2027-01-09 12:00' +%s
```

## Regenerating from the scrape

This is destructive: `migrate_to_gh_pages.py` rewrites every page, stylesheet,
script, and asset, and clears `assets/images/` and `assets/downloads/` before
copying referenced files. Commit first, and only do this when changing the
converter.

The raw scrape is in commit `6dde857` ("Raw scraped mirror"):

```bash
git checkout 6dde857 -- frc5549.squarespace.com \
  images.squarespace-cdn.com static1.squarespace.com \
  definitions.sqspcdn.com file.squarespace-cdn.com

python3 migrate_to_gh_pages.py --dry-run
python3 migrate_to_gh_pages.py --output /tmp/gh-pages-review
python3 migrate_to_gh_pages.py --prune-source
```

Use `--output <dir>` to review a rebuild before replacing the committed site.
