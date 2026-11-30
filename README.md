# Gryphon Robotics website

Standalone static site for FRC Team 5549, converted from the original
Squarespace scrape. There is no Squarespace runtime, theme CSS, inline JSON,
CDN JavaScript, or build step — just HTML, CSS, a small local script (menu
and countdown), images, and the team's PDF downloads.

## Layout

- `index.html` — home page (`/`)
- `<page>/index.html` — one folder per page, served as `/<page>/`
- `assets/css/site.css`, `assets/js/site.js` — the entire styling and interactivity
- `assets/images/`, `assets/downloads/` — only referenced files; images are
  deduplicated by content, and repeated gallery entries are collapsed
- `.nojekyll` — tells GitHub Pages to serve the folders verbatim
- `favicon.ico` — root copy for tools that probe the default icon URL; pages
  still link to `assets/images/favicon-100w.ico` so base paths keep working

Original two-column leadership pages (and other multi-column layouts) are
kept as responsive CSS grids instead of being flattened into one column.
The home-page kickoff countdown is also local: `assets/js/site.js` counts down
to the original January 9, 2027, 12:00 PM ET deadline without Logwork. The
centered “Welcome to / Gryphon Robotics / FRC 5549” banner keeps the original
wide-tracked Proxima Nova / Montserrat look via local font stacks. Sponsor/logo
images that are white on transparent sit on a black figure background for
contrast, and the four home-page feature tiles use equal square image areas.
The JS-only contact form is replaced with mailto links.

All internal links and asset paths are relative, so the site works from a
project URL such as `username.github.io/repo/` as well as from a custom domain.

## Publishing on GitHub Pages

The site is plain static output with `.nojekyll`; no Jekyll build or Actions
workflow is needed. In **Settings → Pages**, choose **Deploy from a branch**,
then select branch `github-pages` and folder `/ (root)`.

### Project site — `https://<username>.github.io/<repo>/`

Keep the repository name as-is. Push to `github-pages`, then in
**Settings → Pages** select **Deploy from a branch → github-pages → / (root)**
and save. GitHub republishes automatically on each push.

### User/default site — `https://<username>.github.io/`

Rename the repository to exactly `<username>.github.io` under
**Settings → General → Repository name**. GitHub normally updates the remote
URL; if it does not, run:

```bash
git remote set-url origin git@github.com:<username>/<username>.github.io.git
```

Keep Pages set to `github-pages` / `/ (root)`. The site will move to
`https://<username>.github.io/`, and the old project URL will stop working, so
update any links you have shared. No content changes are needed because all
links and assets are relative.

A custom domain can be used instead of renaming by adding it under
**Settings → Pages → Custom domain** and configuring DNS.

## Handoff: day-to-day work

The site is already built and served directly from this repository. For normal
content changes, edit the generated files rather than regenerating:

1. `git pull`
2. Edit the relevant page (`index.html` for home, `<slug>/index.html` for
   others), or a file under `assets/images/`, `assets/downloads/`,
   `assets/css/site.css`, or `assets/js/site.js`.
3. Preview locally with `python3 -m http.server 8000`, then open
   `http://localhost:8000/`.
4. `git add`, `git commit`, and `git push` to `github-pages`. GitHub republishes
   automatically.

Keep links relative: `assets/...` from the home page and `../assets/...` from a
page folder. That keeps both deployment targets working.

### Regeneration is destructive

`migrate_to_gh_pages.py` rewrites every page, stylesheet, script, and asset
from the raw scrape in `6dde857`. It clears `assets/images/` and
`assets/downloads/` before copying referenced files, so manual edits or newly
added images in those folders will be lost. Only regenerate when changing the
converter itself — commit first, then review the diff.

### Adding a page

Copy an existing `<slug>/index.html`, update its content, and add the link to
the `<nav>` block in every page; navigation is currently baked into each page.
Keep paths relative. For larger changes, teach `migrate_to_gh_pages.py` about
the new page and regenerate from scratch instead.

### Style and behavior notes

- `assets/css/site.css` contains all styling, including the centered dark
  banner, black-backed sponsor figures, equal-sized home feature tiles, and
  responsive two-column grids.
- `assets/js/site.js` handles the mobile menu and the local kickoff countdown.
- White-on-transparent sponsor/logo images need the black figure background
  to stay visible.

The countdown deadline is the `data-deadline` Unix timestamp in `index.html`;
update that number and the visible `<p class="countdown-date">` text together.
To get the timestamp for a local kickoff time:

```bash
TZ=America/New_York date -d '2027-01-09 12:00' +%s
```

## Regenerating from the scrape

`migrate_to_gh_pages.py` performs the conversion. The raw scraped directories
were removed from the working tree after conversion; they remain available in
git history in commit `6dde857` ("Raw scraped mirror"):

```bash
git checkout 6dde857 -- frc5549.squarespace.com \
  images.squarespace-cdn.com static1.squarespace.com \
  definitions.sqspcdn.com file.squarespace-cdn.com

python3 migrate_to_gh_pages.py --dry-run
python3 migrate_to_gh_pages.py --prune-source
```

Use `--output <dir>` to generate into a different directory for review.
