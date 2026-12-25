"""Comprehensive test suite for the enzokro.dev publishing platform and CLI."""

from __future__ import annotations

import datetime
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from enzokro.app import create_app
from enzokro.cli import main as cli_main
from enzokro.config import SiteConfig
from enzokro.render import extract_directives, render_item, strip_directive_lines
from enzokro.store import get_store, parse_date


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app())


def test_health_and_core_pages(client: TestClient) -> None:
    assert client.get("/health").status_code == 200
    for path in ("/", "/blog", "/blog/", "/blog/series", "/blog/series/", "/explorations", "/explorations/"):
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} returned {resp.status_code}"
        assert "Chris Kroenke" in resp.text
        assert 'rel="canonical"' in resp.text
        assert 'property="og:title"' in resp.text
        # No RSS or X/Twitter links anywhere
        assert "feed.xml" not in resp.text
        assert "rss.xml" not in resp.text
        assert "x.com" not in resp.text
        assert "twitter.com" not in resp.text
        assert "@enzokro_" not in resp.text


def test_homepage_shows_recent_posts_only(client: TestClient) -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Recent Posts" in resp.text
    assert "Latest Writing" not in resp.text
    assert "Series &amp; Courses" not in resp.text
    assert "Series & Courses" not in resp.text
    assert "Verified Learning: A Continuous Eval Harness for Agent Self-Improvement" in resp.text
    assert "/static/img/avatar.png" in resp.text
    assert "/static/img/logo.png" not in resp.text
    assert 'rel="apple-touch-icon"' in resp.text
    assert "https://github.com/enzokro" in resp.text

    fav = client.get("/favicon.ico", follow_redirects=False)
    assert fav.status_code == 301
    assert fav.headers["location"].startswith("/static/img/avatar.png")


def test_rss_and_drafts_never_exposed_on_web(client: TestClient) -> None:
    for blocked in (
        "/feed.xml",
        "/rss.xml",
        "/feed.json",
        "/index.xml",
        "/blog/index.xml",
        "/drafts",
        "/drafts/",
        "/drafts/mlsd-rec-framework",
        "/drafts/will-gs",
        "/media/drafts/mlsd-rec-framework/index.md",
    ):
        resp = client.get(blocked, follow_redirects=False)
        assert resp.status_code == 404, f"Expected 404 for {blocked}, got {resp.status_code}"


def test_date_parsing_and_reverse_chronological_sort(client: TestClient) -> None:
    assert parse_date("11/21/2022") == datetime.date(2022, 11, 21)
    assert parse_date("2026-01-23") == datetime.date(2026, 1, 23)

    store = get_store(include_drafts=False)
    dates = [p.date for p in store.posts]
    assert dates == sorted(dates, reverse=True)
    assert store.posts[0].slug == "verified-learning"
    assert len(store.posts) == 13
    assert len(store.series) == 2
    assert len(store.by_series_slug["llms-course"].items) == 6
    assert len(store.by_series_slug["guidance-expts"].items) == 9
    assert len(store.drafts) == 0
    # LLM merged into LLMs, and /blog filter bar stays uncluttered (recurring topics only)
    tag_names = {t for t, _ in store.post_tags}
    assert "LLM" not in tag_names
    assert "LLMs" in tag_names
    blog_html = client.get("/blog").text
    assert 'href="/blog?tag=LLMs"' in blog_html
    assert 'href="/blog?tag=SLERP"' not in blog_html
    assert 'href="/blog?tag=spectrogram normalizations"' not in blog_html


def test_directive_parsing_and_no_leaks(client: TestClient) -> None:
    cases = [
        ("#| echo: false\nprint(1)", {"echo:": ["false"]}, "print(1)"),
        ("#|echo: false\n#|output: true\nx = 1", {"echo:": ["false"], "output:": ["true"]}, "x = 1"),
        ("# | code-fold: true\nx = 2", {"code-fold:": ["true"]}, "x = 2"),
        ("#| hide\nimport nbdev; nbdev.nbdev_export()", {"hide": ["true"]}, "import nbdev; nbdev.nbdev_export()"),
    ]
    for src, exp_dirs, exp_body in cases:
        cell = SimpleNamespace(source=src)
        assert extract_directives(cell) == exp_dirs
        assert strip_directive_lines(src) == exp_body

    r_rayleigh = client.get("/blog/rayleigh-init")
    assert r_rayleigh.status_code == 200
    assert "#|echo: false" not in r_rayleigh.text
    assert "#|output: true" not in r_rayleigh.text

    r_spec = client.get("/blog/spec-norms")
    assert r_spec.status_code == 200
    assert "#| hide" not in r_spec.text
    assert "nbdev_export()" not in r_spec.text
    assert "/media/posts/spec-norms/violin_spec.png" in r_spec.text


def test_security_path_traversal_and_source_hiding(client: TestClient) -> None:
    for evil in ("/etc/passwd", "../main.py", ".env", "main.py", "content/about.md", "blog/../../etc/passwd"):
        resp = client.get("/blog/blog_post", params={"fpath": evil}, follow_redirects=False)
        assert resp.status_code == 404

    for bad_media in (
        "/media/posts/verified-learning/../../about.md",
        "/media/posts/long-late-chunking/pyproject.toml",
        "/media/posts/verified-learning/../../../.env",
        "/media/drafts/mlsd-rec-framework/index.md",
    ):
        resp = client.get(bad_media)
        assert resp.status_code == 404, f"Expected 404 for {bad_media}, got {resp.status_code}"


def test_aliases_and_legacy_redirects(client: TestClient) -> None:
    r_alias = client.get("/blog/helix-orchestrator", follow_redirects=False)
    assert r_alias.status_code == 301
    assert r_alias.headers["location"] == "/blog/verified-learning"

    r_fpath = client.get(
        "/blog/blog_post",
        params={"fpath": "blog/012_helix_orchestrator/helix_orchestrator.ipynb"},
        follow_redirects=False,
    )
    assert r_fpath.status_code == 301
    assert r_fpath.headers["location"] == "/blog/verified-learning"

    r_series = client.get("/blog/series_detail", params={"series_name": "llms-course"}, follow_redirects=False)
    assert r_series.status_code == 301
    assert r_series.headers["location"] == "/blog/series/llms-course"

    r_q1 = client.get("/blog/posts/2022-11-15-guidance-expts-1/", follow_redirects=False)
    assert r_q1.status_code == 301
    assert r_q1.headers["location"] == "/blog/series/guidance-expts/guidance-expts-1"

    r_q2 = client.get("/blog/posts/fractal-llms/00-Overview/", follow_redirects=False)
    assert r_q2.status_code == 301
    assert r_q2.headers["location"] == "/blog/series/llms-course/overview"

    assert client.get("/blog/static/imgs/violin_spec.png").status_code == 200
    assert client.get("/blog/static/imgs/LandingPage.png").status_code == 200


def test_all_published_items_render_with_colocated_media_and_lazy_assets(client: TestClient) -> None:
    store = get_store(include_drafts=False)
    assert len(store.all_published) == 28
    for item in store.all_published:
        resp = client.get(item.url)
        assert resp.status_code == 200, f"{item.url} returned {resp.status_code}"
        assert item.title in resp.text
        assert resp.text.count("<h1") == 1
        assert "Share &amp; Source" in resp.text
        assert "Share on X" not in resp.text
        assert 'id="utterances-container"' in resp.text
        assert len(resp.text) < 2_000_000, f"{item.url} HTML too large ({len(resp.text)} bytes)"
        if item.cover_url:
            img_resp = client.get(item.cover_url)
            assert img_resp.status_code == 200, f"Cover {item.cover_url} failed for {item.url}"

    heavy = store.by_series_item[("guidance-expts", "guidance-expts-6")]
    rendered = render_item(heavy, Path(__file__).resolve().parent.parent / "static" / "img")
    assert len(rendered.nb_assets) > 0
    first_name = next(iter(rendered.nb_assets.keys()))
    r_png = client.get(f"/media/nb/{heavy.bundle_key}/{first_name}")
    assert r_png.status_code == 200
    assert r_png.headers["content-type"].startswith("image/")


def test_dynamic_og_svg_endpoint(client: TestClient) -> None:
    resp = client.get("/og/post/verified-learning.svg")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("image/svg+xml")
    assert "Verified Learning" in resp.text


def test_search_sitemap_and_robots(client: TestClient) -> None:
    sj = client.get("/search.json")
    assert sj.status_code == 200
    sdata = json.loads(sj.text)
    assert len(sdata) == 28

    sm = client.get("/sitemap.xml")
    assert sm.status_code == 200
    assert "https://enzokro.dev/blog/verified-learning" in sm.text

    rob = client.get("/robots.txt")
    assert rob.status_code == 200
    assert "Sitemap: https://enzokro.dev/sitemap.xml" in rob.text


def test_cli_new_publish_check_and_html_exploration(tmp_path: Path) -> None:
    (tmp_path / "static" / "img").mkdir(parents=True)
    (tmp_path / "static" / "css").mkdir(parents=True)
    (tmp_path / "static" / "js").mkdir(parents=True)
    (tmp_path / "content" / "posts").mkdir(parents=True)
    (tmp_path / "content" / "series").mkdir(parents=True)
    (tmp_path / "content" / "explorations").mkdir(parents=True)
    (tmp_path / "content" / "drafts").mkdir(parents=True)
    (tmp_path / "content" / "about.md").write_text("Hello world.", encoding="utf-8")

    cfg = SiteConfig(root_dir=tmp_path)

    # 1. Draft created internally — NOT reachable over web until explicitly published
    assert cli_main(["new", "post", "Cyclostationary Signals", "--format", "md", "--draft", "--tags", "DSP,PyTorch"], config=cfg) == 0
    draft_file = tmp_path / "content" / "drafts" / "cyclostationary-signals" / "index.md"
    assert draft_file.is_file()

    tmp_client = TestClient(create_app(cfg))
    assert tmp_client.get("/drafts/cyclostationary-signals").status_code == 404
    assert tmp_client.get("/blog/cyclostationary-signals").status_code == 404

    # 2. Explicitly promote draft -> published post
    assert cli_main(["publish", "cyclostationary-signals"], config=cfg) == 0
    assert not draft_file.exists()
    today = datetime.date.today().isoformat()
    pub_file = tmp_path / "content" / "posts" / f"{today}-cyclostationary-signals" / "index.md"
    assert pub_file.is_file()

    # 3. Scaffold an interactive HTML exploration
    assert cli_main(["new", "exploration", "Interactive Roofline", "--format", "html", "--tags", "GPUs"], config=cfg) == 0
    exp_file = tmp_path / "content" / "explorations" / "interactive-roofline" / "index.html"
    assert exp_file.is_file()

    # 4. Run CLI check & list
    assert cli_main(["check"], config=cfg) == 0
    assert cli_main(["list"], config=cfg) == 0

    # 5. Verify both published routes live in FastHTML app
    r_post = tmp_client.get("/blog/cyclostationary-signals")
    assert r_post.status_code == 200
    assert "Cyclostationary Signals" in r_post.text

    r_exp = tmp_client.get("/explorations/interactive-roofline")
    assert r_exp.status_code == 200
    assert "/explorations/interactive-roofline/raw" in r_exp.text
    r_raw = tmp_client.get("/explorations/interactive-roofline/raw")
    assert r_raw.status_code == 200
    assert "Interactive Roofline" in r_raw.text


def test_merge_n_bsts_editorial_polish_and_cover_dedup(client: TestClient) -> None:
    r_bst = client.get("/blog/merge-n-bsts")
    assert r_bst.status_code == 200
    # Subtitle should not be duplicated as a leading blockquote in the article body
    lead = "Using functional python tools to merge several Binary Trees together."
    body_start = r_bst.text.index("<body")
    body_html = r_bst.text[body_start:]
    assert body_html.count(lead) == 1
    # Cover image renders once above the article
    assert 'class="article-cover"' in body_html
    assert body_html.count("/media/posts/merge-n-bsts/merging_bts.png") == 1
    # Cleaned 2022 prose & code accuracy
    assert "Merging only two Binary Trees" in body_html
    assert "Merging an arbitrary number of Binary Trees" in body_html
    assert "*args: Optional[TreeNode]" in body_html
    assert "left and and right" not in body_html
    assert 'id="footnotes"' in body_html

    # Posts whose cover image is already inline should NOT double-render an article-cover figure
    r_spec = client.get("/blog/spec-norms")
    assert r_spec.status_code == 200
    spec_body = r_spec.text[r_spec.text.index("<body") :]
    assert 'class="article-cover"' not in spec_body
    assert spec_body.count("/media/posts/spec-norms/violin_spec.png") == 1
    assert spec_body.count("Scaling spectrograms for classification tasks with neural networks.") == 1

    # Static assets use content-hash cache-busting query params
    assert "/static/css/style.css?v=" in r_bst.text
    assert "/static/js/site.js?v=" in r_bst.text

    # CSS tokens are namespaced (--ek-*) so FrankenUI dark mode cannot clobber --accent
    css = client.get("/static/css/style.css")
    assert css.status_code == 200
    assert "--ek-accent:" in css.text
    assert "var(--accent)" not in css.text


def test_ux_audit_enhancements_across_archetypes(client: TestClient) -> None:
    # 1. Quarto callouts render semantically (no raw :::: {.callout-note}) and NB images have dimensions
    r_slerp = client.get("/blog/pytorch-slerp")
    assert r_slerp.status_code == 200
    assert ":::: {.callout-note}" not in r_slerp.text
    assert 'class="callout callout-note"' in r_slerp.text
    assert "nb-light-canvas" in r_slerp.text
    assert 'width="' in r_slerp.text and 'height="' in r_slerp.text

    # 2. No empty <pre> code blocks on rayleigh-init; matplotlib outputs carry light-canvas + dimensions
    r_ray = client.get("/blog/rayleigh-init")
    assert r_ray.status_code == 200
    assert "<pre><code" not in r_ray.text.replace("<pre><code class='nohighlight'>", "") or "</code></pre>" in r_ray.text
    assert '<pre class="cck-pre"><code class="cck-code-block"></code></pre>' not in r_ray.text
    assert "nb-light-canvas" in r_ray.text

    # 3. ASCII diagram protected from highlight.js auto-guessing on verified-learning + comments fallback
    r_vl = client.get("/blog/verified-learning")
    assert r_vl.status_code == 200
    assert 'data-block-kind="diagram"' in r_vl.text
    assert "nohighlight" in r_vl.text
    assert 'id="comments-fallback"' in r_vl.text

    # 4. Document-level code-fold honored on spec-norms
    r_spec = client.get("/blog/spec-norms")
    assert r_spec.status_code == 200
    assert '<details class="code-fold">' in r_spec.text

    # 5. Math preserved cleanly in TOC on guidance-expts-6 + bounded stream outputs + symmetric series nav
    r_cfg = client.get("/blog/series/guidance-expts/guidance-expts-6")
    assert r_cfg.status_code == 200
    assert "The final check: G from 0.1 to 0.2" in r_cfg.text
    assert "nb-stream-scroll" in r_cfg.text
    assert "series-nav-prev" in r_cfg.text and "series-nav-all" in r_cfg.text and "series-nav-next" in r_cfg.text

    # 6. Public /explorations has clean reader copy (no CLI scaffolding), and nav hides Explorations while empty
    r_home = client.get("/")
    assert r_home.status_code == 200
    assert 'href="/explorations"' not in r_home.text
    assert ">Notebook<" not in r_home.text
    r_exp = client.get("/explorations")
    assert r_exp.status_code == 200
    assert "uv run blog new" not in r_exp.text
    assert "Coming Soon" in r_exp.text


def test_unknown_routes_return_404(client: TestClient) -> None:
    for path in ("/blog/nonexistent-post-xyz", "/blog/series/nonexistent", "/explorations/nope", "/totally-missing"):
        resp = client.get(path)
        assert resp.status_code == 404
        assert "404" in resp.text
