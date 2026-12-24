# enzokro.dev

Chris Kroenke's personal site, technical blog, and lab notebook at **[https://enzokro.dev](https://enzokro.dev)**.

Built with **FastHTML**, **MonsterUI**, and **execnb** — designed to make publishing Markdown articles, Jupyter notebooks, multi-part series, and interactive HTML explorations effortless.

---

## Repository Layout

```text
cck-blog/
├── main.py                      # Thin server entrypoint (Railway / uvicorn)
├── enzokro/                     # Publishing engine & authoring CLI
│   ├── app.py                   # Routes, media serving, legacy 301 redirects
│   ├── cli.py                   # `uv run blog new | publish | list | check | dev`
│   ├── config.py                # SiteConfig & env vars
│   ├── feeds.py                 # Sitemap, robots.txt, search index, OG/SEO meta
│   ├── models.py                # ContentItem, SeriesInfo, RenderedContent
│   ├── og.py                    # Dynamic 1200×630 SVG OpenGraph cards
│   ├── render.py                # Markdown + Notebook + HTML renderer, #| directives, TOC
│   ├── store.py                 # Bundle discovery, mtime caching, alias & legacy maps
│   └── ui.py                    # Editorial layout, search, share bar, comments
├── static/                      # Site chrome only (css/, js/, img/)
├── content/                     # 100% self-contained writing bundles
│   ├── about.md                 # Homepage bio
│   ├── posts/                   # Standalone articles (YYYY-MM-DD-slug/)
│   ├── series/                  # Multi-part courses & arcs (with series.yaml)
│   ├── explorations/            # Lab notes, benchmarks, interactive HTML demos
│   └── drafts/                  # Internal-only WIP bundles (never exposed on the web)
└── tests/
    └── test_blog.py
```

Every post, series lesson, exploration, and draft is a **self-contained folder**: put `index.md`, `index.ipynb`, or `index.html` together with its own `cover.png`, figures, or companion files inside the same folder. Relative images resolve automatically—no global image dumping ground.

---

## Authoring Workflow (`uv run blog`)

```bash
# Start local dev server (live reload)
uv run blog dev

# Scaffold a new post, internal draft, exploration, or series
uv run blog new post "Cyclostationary Signal Processing" --format md --draft --tags "DSP,PyTorch"
uv run blog new exploration "Flash Attention Roofline" --format html --tags "GPUs,triton"
uv run blog new series "flash-attention" "Flash Attention from First Principles"

# Explicitly promote an internal draft from content/drafts/ -> content/posts/YYYY-MM-DD-<slug>/
uv run blog publish cyclostationary-signal-processing

# List all content (posts, series, explorations, internal drafts)
uv run blog list

# Validate frontmatter, cover images, directives, slugs, and render every published page
uv run blog check

# Run the automated test suite
uv run pytest
```

### Supported Formats
- **Markdown (`index.md`):** Standard YAML frontmatter (`title`, `date`, `description`, `image`, `tags`, `aliases`, `toc`, `draft`, `status`).
- **Jupyter Notebook (`index.ipynb`):** Frontmatter in cell 0; supports `#| hide`, `#| echo: false`, `#| output: false`, `#| include: false`, `#| code-fold: true`; inline PNG/JPEG outputs are automatically extracted into lazy-loaded browser-cached `/media/nb/...` assets.
- **Interactive HTML (`index.html` + `meta.yaml`):** Great for standalone visualizations, interactive reports, or WebGL demos under `content/explorations/`.

---

## Deployment (Railway)

Pushing to `main` builds the `Dockerfile` on Railway automatically.

| Env Var | Default | Purpose |
|---|---|---|
| `PORT` | `8080` | Listening port (set by Railway) |
| `SITE_URL` | `https://enzokro.dev` | Canonical URL for sitemap and OG tags |
| `COMMENTS_REPO` | `enzokro/chaski_comments` | Utterances GitHub repo (leave empty to disable) |
| `RELOAD` | `false` | Enables uvicorn live reload locally |
