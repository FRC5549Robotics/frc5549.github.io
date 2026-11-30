# Gryphon Robotics website

Student-maintained static site for FRC Team 5549. There is no build step and no
runtime dependency: edit the committed HTML, CSS, JS, images, and PDFs directly,
then push.

The original Squarespace-to-GitHub-Pages conversion was a one-time import. The
converter and raw scrape are historical artifacts kept on the
`squarespace-mirror` branch; students do not need them.

## What's here

- `index.html` — home page; `<slug>/index.html` — every other page
- `assets/css/site.css`, `assets/js/site.js` — styling, mobile menu, countdown
- `assets/images/`, `assets/downloads/` — only referenced, deduplicated files
- `.nojekyll` and `favicon.ico` — GitHub Pages and default-icon support
- `404.html` — custom not-found page
- `check_site.py` — stdlib validator for links, structure, and contrast

Generated pages already have one `<h1>`, a meta description, and non-filename
alt text — keep those when editing by hand.

Layouts are responsive grids; the countdown and centered banner are local. All
links and assets are relative, so both `https://<username>.github.io/<repo>/`
and `https://<username>.github.io/` work without edits.

## Publishing

Make `main` the repository's default branch. In **Settings → Pages**, choose
**Deploy from a branch**, then select `main` and `/ (root)`. Push to `main`;
GitHub republishes automatically. No Jekyll or Actions workflow is needed.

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

Run `python3 check_site.py` before pushing. A GitHub Action runs the same check
on pushes and pull requests to `main`; it does not build or publish the site.

Use relative paths: `assets/...` from the home page and `../assets/...` from a
page folder.

To add a page, copy an existing `<slug>/index.html`, edit it, and add the nav
link to every page — navigation is duplicated intentionally; there is no
generator.

The countdown uses the `data-deadline` timestamp in `index.html`. Update it and
the visible `<p class="countdown-date">` text together:

```bash
TZ=America/New_York date -d '2027-01-09 12:00' +%s
```

## Historical conversion

`migrate_to_gh_pages.py` and the raw Squarespace scrape are kept on the
`squarespace-mirror` branch for provenance only. Do **not** run the converter on
the maintained site: it rewrites every page, stylesheet, script, and asset, and
clears `assets/images/` and `assets/downloads/`, which would discard hand edits.

If you need to inspect or rebuild from the original scrape, work from an
archive checkout, not `main`:

```bash
git worktree add ../frc5549-archive squarespace-mirror
cd ../frc5549-archive
python3 migrate_to_gh_pages.py --dry-run
python3 migrate_to_gh_pages.py --output /tmp/gh-pages-review
```

Never copy generated output back over `main` without reviewing the diff.
