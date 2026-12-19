# How the dashboard is built and published

A walkthrough of [`dashboard/`](../../dashboard/): how a Quarto document
becomes the site at <https://tynardone.github.io/coffee-review/>, and what
publishing does.

## The short version

```
index.qmd + data/gold/coffee.duckdb
  → quarto runs the Python cells (on your machine)
  → pandoc writes the HTML               → dashboard/_site/
  → quarto publish commits _site to the gh-pages branch and pushes it
  → GitHub Pages serves gh-pages as a static site
```

The code runs once, when the site is built. Visitors download finished
HTML and JavaScript; no server runs code for them. So the site changes only
when you publish: pushing to `main` doesn't touch it.

## The source

Two files in `dashboard/`:

- **`index.qmd`**: the page. It's Markdown with Python cells
  (` ```{python} ` blocks) between the text.
  - The first cell opens the gold database (`COFFEE_REVIEW_GOLD_PATH`, or
    `data/gold/coffee.duckdb` by default).
  - Every later cell calls one function in
    [`coffee_review.dashboard.queries`](../../src/coffee_review/dashboard/queries.py)
    and returns a Plotly chart, a table or a line of text. The queries are
    tested in `tests/dashboard/`; the page only lays out what they return.
  - Headings make the layout: `# Keywords` is a page in the top bar,
    `## Row` is a row of cards, and `## Row {.tabset}` shows that row's cards
    as tabs. A cell's `#| title:` line is its card's title.
  - The **Findings** page is different too: it shows model results, not
    query results. Its cells call one function,
    [`coffee_review.analysis.findings.price_findings`](../../src/coffee_review/analysis/findings.py),
    which refits the price models from gold on every render (about a
    second) and returns the frames and the computed takeaway sentences. The
    page imports the analysis code directly, because the `dashboard`
    package may not (import-linter's layers). Each chart is built inside a
    small function, because the Jupyter kernel displays every top-level
    expression and assignment in a cell, which would draw a chart several
    times. Its value-map cards call
    [`coffee_review.analysis.value_map.value_map`](../../src/coffee_review/analysis/value_map.py)
    the same way: a scatter of price against rating with the typical line,
    and tabs listing the five coffees furthest above and below typical for
    their rating and for their origin (titles go through the escaping
    `table` helper).
    Its Geisha row calls
    [`coffee_review.analysis.geisha.geisha_findings`](../../src/coffee_review/analysis/geisha.py):
    the Geisha premium by period for all Geishas and for each kind (Panama;
    grown elsewhere and roasted in Taiwan; roasted elsewhere), and a table
    of each kind's price premium beside its cup premium. It shows the
    "not enough" note when there are no Geishas to fit.
  - The **Find a coffee** page is different: its filtering runs in the
    reader's browser. A Python cell passes the finder's rows (names, scores
    and prices, never review text) to the page the way Quarto's `ojs_define`
    does, but with the JSON escaped so a scraped title can't close the
    script tag (`coffee_review/dashboard/ojs.py`), and
    ` ```{ojs} ` cells ([Observable JS](https://quarto.org/docs/interactive/ojs/))
    draw the sidebar's inputs and the table, re-filtering on every change.
    The rows are embedded in `index.html`, which is why the page is larger
    than the others. That data cell can't be `include: false` (which drops
    what it writes), so it sits in the sidebar, where its empty
    output takes no card.
- **`_quarto.yml`**: the project settings: a website built into `_site/`,
  its title and footer, and `echo: false` so the code itself isn't shown.

## Rendering

`uv run quarto render dashboard` (or `quarto preview dashboard`, which also
serves the page locally and re-renders when you save):

1. **Runs the code.** Quarto starts a Python (Jupyter) kernel in the
   project's environment and runs every cell, top to bottom ("Executing
   'index.quarto_ipynb' … Cell 31/31"). It keeps each cell's output.
2. **Writes HTML.** [pandoc](https://pandoc.org/) turns the text and the
   outputs into HTML in Quarto's dashboard theme. Plotly charts are
   embedded with their JavaScript, so hovering and zooming work in the
   browser.
3. **Saves the site** to `dashboard/_site/` (gitignored): `index.html` and a
   folder of styles and scripts.

The site holds only what the cells output: counts, medians, keywords,
charts, and the finder's rows. The gold file and the review text never leave your machine.

## Publishing

```bash
PRE_COMMIT_ALLOW_NO_CONFIG=1 uv run quarto publish gh-pages dashboard
```

1. Quarto asks to update the site, then renders it again, as above.
2. It checks out the repo's **`gh-pages` branch** in a temporary folder.
   That branch holds only the built site, none of the source.
3. It replaces the branch's files with `_site/`, commits ("Built site for
   gh-pages") and pushes.

`PRE_COMMIT_ALLOW_NO_CONFIG=1` is needed because the repo's pre-commit hook
runs on that commit too. `gh-pages` has no `.pre-commit-config.yaml`, so the
hook would refuse it; the variable lets it through.

Before publishing, unset `COFFEE_REVIEW_GOLD_PATH` if it's set: the site is
built from whatever gold file it names.

## GitHub Pages

The repository's **Settings → Pages** serves the `gh-pages` branch. Each
push to it starts a short deployment (under **Actions**, "pages build and
deployment"), and the new site is live within a minute or two. The
repository's front page lists it under **Deployments**.

## In CI

CI (`.github/workflows/ci.yml`) builds a small synthetic gold database
(`scripts/build_fixture_gold.py`) and renders the dashboard from it, so a
change that breaks the page fails CI. CI never publishes: the real data
isn't in the repository, and publishing is a person's decision.

The synthetic data has only a handful of priced reviews, too few to fit the
price models. With fewer than 500 priced reviews, or none from 2010,
`price_findings` returns nothing, and every Findings card shows "Not enough
priced reviews to fit the models." So CI checks that the page builds, and
the tests in `tests/analysis/test_findings.py` check the findings
themselves.

## When something goes wrong

| What you see | Why | What to do |
|---|---|---|
| The commit to `gh-pages` is refused by pre-commit | the variable is missing | run the command with `PRE_COMMIT_ALLOW_NO_CONFIG=1` |
| A cell fails while rendering | no gold file, or it's older than the code | run `uv run coffee-review keywords` and `gold`, then render |
| The live site hasn't changed | Pages is still deploying, or the browser cached the old page | wait a minute, then reload without the cache |
| The site shows test data | `COFFEE_REVIEW_GOLD_PATH` named the fixture | unset it and publish again |
