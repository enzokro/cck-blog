"""FastHTML application factory and all routes for enzokro.dev."""

from __future__ import annotations

import hashlib
import mimetypes
from pathlib import Path

from fasthtml.common import (
    A,
    Article,
    Div,
    FastHTML,
    H1,
    H2,
    Img,
    Link,
    Mount,
    P,
    Script,
    Section,
    StaticFiles,
)
from monsterui.all import Theme, render_md
from starlette.responses import FileResponse, HTMLResponse, RedirectResponse, Response

from enzokro.config import DEFAULT_CONFIG, SiteConfig
from enzokro.feeds import (
    build_robots_txt,
    build_search_index,
    build_sitemap,
    page_meta_tags,
)
from enzokro.og import render_og_svg
from enzokro.render import parse_frontmatter, render_item
from enzokro.store import get_store
from enzokro.ui import (
    main_layout,
    not_found_response,
    post_card,
    render_item_page,
    search_bar,
    series_card,
)


def create_app(config: SiteConfig = DEFAULT_CONFIG) -> FastHTML:
    theme_hdrs = getattr(Theme, config.theme_name, Theme.slate).headers(highlightjs=True, katex=True)
    def _static_versioned(rel: str) -> str:
        p = config.static_dir / rel
        if p.is_file():
            digest = hashlib.sha1(p.read_bytes()).hexdigest()[:8]
            return f"/static/{rel}?v={digest}"
        return f"/static/{rel}"

    avatar_url = _static_versioned("img/avatar.png")
    favicon = Link(rel="icon", type="image/png", href=avatar_url)
    apple_icon = Link(rel="apple-touch-icon", href=avatar_url)

    fonts_hdrs = [
        Link(rel="preconnect", href="https://fonts.googleapis.com"),
        Link(rel="preconnect", href="https://fonts.gstatic.com", crossorigin=""),
        Link(
            rel="stylesheet",
            href=(
                "https://fonts.googleapis.com/css2?"
                "family=Inter:wght@400;500;600;700&"
                "family=JetBrains+Mono:wght@400;500;600&"
                "family=Source+Serif+4:ital,opsz,wght@0,8..60,600;0,8..60,700;0,8..60,800;1,8..60,400&"
                "display=swap"
            ),
        ),
    ]

    style_hdr = Link(rel="stylesheet", href=_static_versioned("css/style.css"))
    script_hdr = Script(src=_static_versioned("js/site.js"), defer=True)
    static_mounts = [
        Mount("/static", StaticFiles(directory=str(config.static_dir))),
    ]

    def _has_explorations() -> bool:
        return bool(get_store(config).explorations)

    def _layout(content, req=None):
        return main_layout(content, req, config, show_explorations=_has_explorations())

    def _not_found(req, message: str):
        return not_found_response(app, req, message, config, show_explorations=_has_explorations())

    def _handle_404(req, exc):
        return _not_found(req, "That page doesn't exist — it may have moved.")

    app = FastHTML(
        hdrs=[*theme_hdrs, *fonts_hdrs, favicon, apple_icon, style_hdr, script_hdr],
        routes=static_mounts,
        body_wrap=_layout,
        exception_handlers={404: _handle_404},
        htmlkw={"lang": "en"},
    )
    rt = app.route
    static_img_dir = config.static_dir / "img"

    def _read_about_md() -> str:
        if not config.about_path.is_file():
            return ""
        raw = config.about_path.read_text(encoding="utf-8", errors="replace")
        _, body = parse_frontmatter(raw)
        return body

    # ------------------------------------------------------------------
    # System, SEO, Search & Dynamic OG Images
    # ------------------------------------------------------------------

    @rt("/health")
    def health():
        return Response("ok", media_type="text/plain")

    @rt("/favicon.ico")
    def favicon_redirect():
        return RedirectResponse(avatar_url, status_code=301)

    @rt("/robots.txt")
    def robots_txt():
        return Response(build_robots_txt(config), media_type="text/plain; charset=utf-8")

    @rt("/sitemap.xml")
    def sitemap_xml():
        store = get_store(config)
        return Response(build_sitemap(store.all_published, store.series, config), media_type="application/xml; charset=utf-8")

    @rt("/search.json")
    def search_json():
        store = get_store(config)
        return Response(
            build_search_index(store.all_published),
            media_type="application/json; charset=utf-8",
            headers={"Cache-Control": "public, max-age=300"},
        )

    @rt("/og/{kind}/{slug}.svg")
    def dynamic_og_svg(kind: str, slug: str):
        store = get_store(config)
        item = None
        if kind == "post":
            item = store.by_post_slug.get(slug)
        elif kind == "exploration":
            item = store.by_exploration_slug.get(slug)
        elif kind == "series":
            for (_, p_slug), p in store.by_series_item.items():
                if p_slug == slug:
                    item = p
                    break
        if not item:
            return Response("Not found", status_code=404, media_type="text/plain")
        return Response(
            render_og_svg(item, config),
            media_type="image/svg+xml; charset=utf-8",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    # ------------------------------------------------------------------
    # Bundle Media & Lazy Notebook Output Assets (strict containment!)
    # ------------------------------------------------------------------

    @rt("/media/nb/{bundle_key:path}/{asset_name}")
    def notebook_asset(bundle_key: str, asset_name: str):
        store = get_store(config)
        item = store.by_bundle_key.get(bundle_key)
        if not item or item.kind == "draft":
            return Response("Not found", status_code=404, media_type="text/plain")
        rendered = render_item(item, static_img_dir)
        asset = rendered.nb_assets.get(asset_name)
        if not asset:
            return Response("Not found", status_code=404, media_type="text/plain")
        raw_bytes, media_type = asset
        return Response(
            content=raw_bytes,
            media_type=media_type,
            headers={"Cache-Control": "public, max-age=86400, immutable"},
        )

    @rt("/media/{kind}/{rest:path}")
    def bundle_media(kind: str, rest: str):
        if kind == "drafts":
            return Response("Not found", status_code=404, media_type="text/plain")
        store = get_store(config)
        parts = [p for p in rest.split("/") if p]
        if kind == "series":
            if len(parts) < 3:
                return Response("Not found", status_code=404, media_type="text/plain")
            bundle_key = f"series/{parts[0]}/{parts[1]}"
            rel_file = "/".join(parts[2:])
        else:
            if len(parts) < 2:
                return Response("Not found", status_code=404, media_type="text/plain")
            bundle_key = f"{kind}/{parts[0]}"
            rel_file = "/".join(parts[1:])

        item = store.by_bundle_key.get(bundle_key)
        if not item or item.kind == "draft":
            return Response("Not found", status_code=404, media_type="text/plain")

        bundle_root = item.bundle_dir.resolve()
        candidate = (bundle_root / rel_file).resolve()
        if not candidate.is_file() or not candidate.is_relative_to(bundle_root):
            return Response("Not found", status_code=404, media_type="text/plain")
        if candidate.suffix.lower() in {".py", ".env", ".yaml", ".yml", ".toml", ".db", ".sqlite"} or candidate.name.startswith("."):
            return Response("Not found", status_code=404, media_type="text/plain")

        media_type, _ = mimetypes.guess_type(str(candidate))
        return FileResponse(
            candidate,
            media_type=media_type or "application/octet-stream",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    # Backwards-compatible image route for any external hotlinks to /blog/static/imgs/<name>
    @rt("/blog/static/imgs/{filename}")
    def legacy_static_image(filename: str):
        safe_name = Path(filename).name
        if safe_name in ("LandingPage.png", "logo.png") and (static_img_dir / "avatar.png").is_file():
            return FileResponse(static_img_dir / "avatar.png", headers={"Cache-Control": "public, max-age=86400"})
        if (static_img_dir / safe_name).is_file():
            return FileResponse(static_img_dir / safe_name, headers={"Cache-Control": "public, max-age=86400"})
        store = get_store(config)
        found = store.legacy_image_paths.get(safe_name)
        if found and found.is_file():
            return FileResponse(found, headers={"Cache-Control": "public, max-age=86400"})
        return Response("Not found", status_code=404, media_type="text/plain")

    # ------------------------------------------------------------------
    # Homepage (Bio + Recent Posts only)
    # ------------------------------------------------------------------

    @rt("/")
    def home():
        store = get_store(config)
        recent_posts = store.posts[:4]

        hdrs = page_meta_tags(
            title=config.site_name,
            description=config.description,
            path="/",
            config=config,
            image="/static/img/avatar.png",
        )

        body = Div(
            Section(
                Img(
                    src="/static/img/avatar.png",
                    alt=f"Portrait of {config.site_name}",
                    cls="hero-avatar",
                    width="148",
                    height="148",
                ),
                H1(config.site_name, cls="hero-name"),
                P(config.tagline, cls="hero-tagline"),
                Div(
                    A("GitHub", href=config.github_url, target="_blank", rel="noopener noreferrer", cls="social-chip"),
                    cls="social-row",
                ),
                Article(render_md(_read_about_md()), cls="hero-bio"),
                cls="hero-wrap",
            ),
            Section(
                Div(
                    H2("Recent Posts"),
                    A("All articles →", href="/blog", cls="section-more"),
                    cls="section-header",
                ),
                Div(*[post_card(p) for p in recent_posts], cls="post-list"),
                cls="home-section",
            )
            if recent_posts
            else "",
        )
        return (*hdrs, body)

    # ------------------------------------------------------------------
    # Articles Index & Series
    # ------------------------------------------------------------------

    @rt("/blog")
    @rt("/blog/")
    def blog_index(tag: str = ""):
        store = get_store(config)
        posts = store.posts
        active_tag = tag.strip()
        if active_tag:
            tl = active_tag.lower()
            posts = tuple(p for p in posts if any(t.lower() == tl for t in p.tags))

        # Keep the topic bar uncluttered: show recurring topics (>=2 posts),
        # plus the currently active tag if the reader clicked a niche tag from an article.
        featured_tags = [(t, c) for t, c in store.post_tags if c >= 2][:8]
        if active_tag and not any(t.lower() == active_tag.lower() for t, _ in featured_tags):
            featured_tags.append((active_tag, len(posts)))

        pills = [
            A(
                "All",
                href="/blog",
                cls="topic-chip active" if not active_tag else "topic-chip",
            )
        ]
        for t_name, _count in featured_tags:
            is_act = active_tag.lower() == t_name.lower()
            pills.append(
                A(t_name, href=f"/blog?tag={t_name}", cls="topic-chip active" if is_act else "topic-chip")
            )

        hdrs = page_meta_tags(
            title=f"Articles · {active_tag}" if active_tag else "Articles",
            description=config.description,
            path="/blog",
            config=config,
        )
        body = Div(
            Div(
                H1("Articles", cls="page-title"),
                P("Long-form notes and executable notebooks on ML, signal processing, and agentic systems.", cls="page-subtitle"),
                cls="page-header",
            ),
            search_bar(),
            Div(*pills, cls="tag-filter-bar"),
            Div(
                *[post_card(p) for p in posts]
                if posts
                else [P("No articles found for that tag.", cls="page-subtitle")],
                id="article-list",
                cls="post-list",
            ),
            P("No matching articles.", id="search-empty-state", cls="search-empty hidden"),
        )
        return (*hdrs, body)

    @rt("/blog/series")
    @rt("/blog/series/")
    def series_index():
        store = get_store(config)
        hdrs = page_meta_tags(
            title="Series",
            description="Multi-part technical series and courses by Chris Kroenke.",
            path="/blog/series",
            config=config,
        )
        body = Div(
            Div(
                H1("Series", cls="page-title"),
                P("Multi-part technical deep dives and course notebooks.", cls="page-subtitle"),
                cls="page-header",
            ),
            Div(*[series_card(s) for s in store.series], cls="series-grid")
            if store.series
            else P("No series published yet.", cls="page-subtitle"),
        )
        return (*hdrs, body)

    # ------------------------------------------------------------------
    # Explorations (Lab notes, interactive HTML demos, benchmarks)
    # ------------------------------------------------------------------

    @rt("/explorations")
    @rt("/explorations/")
    def explorations_index():
        store = get_store(config)
        hdrs = page_meta_tags(
            title="Explorations",
            description="Lab notes, benchmarks, errata ledgers, and interactive technical explorations.",
            path="/explorations",
            config=config,
        )
        empty_el = Div(
            H2("Coming Soon", cls="empty-card-title"),
            P(
                "Short lab notes, interactive visualizations, and technical benchmarks will live here. "
                "In the meantime, browse the long-form articles or multi-part technical series.",
                cls="empty-card-desc",
            ),
            Div(
                A("Browse Articles →", href="/blog", cls="btn-primary-link"),
                A("Explore Series", href="/blog/series", cls="share-btn"),
                cls="empty-state-actions",
            ),
            cls="empty-state-card",
        )
        body = Div(
            Div(
                H1("Explorations", cls="page-title"),
                P("Lab notes, benchmarks, visualizers, and interactive experiments.", cls="page-subtitle"),
                cls="page-header",
            ),
            Div(*[post_card(e) for e in store.explorations], cls="post-list")
            if store.explorations
            else empty_el,
        )
        return (*hdrs, body)

    @rt("/explorations/{slug}/raw")
    def exploration_raw_html(req, slug: str):
        store = get_store(config)
        item = store.by_exploration_slug.get(slug)
        if not item or item.format != "html":
            return _not_found(req, "Interactive exploration not found.")
        return HTMLResponse(item.source_path.read_text(encoding="utf-8", errors="replace"))

    @rt("/explorations/{slug}")
    @rt("/explorations/{slug}/")
    def exploration_detail(req, slug: str):
        store = get_store(config)
        item = store.by_exploration_slug.get(slug)
        if not item:
            return _not_found(req, "That exploration could not be found.")
        rendered = render_item(item, static_img_dir)
        return render_item_page(item, rendered, config=config)

    # ------------------------------------------------------------------
    # Legacy Redirects (100% URL continuity + zero path traversal)
    # ------------------------------------------------------------------

    @rt("/blog/blog_post")
    def legacy_blog_post(req, fpath: str = ""):
        store = get_store(config)
        target = store.resolve_legacy_fpath(fpath)
        if not target:
            return _not_found(req, "That article could not be found.")
        return RedirectResponse(target, status_code=301)

    @rt("/blog/series_detail")
    def legacy_series_detail(req, series_name: str = ""):
        store = get_store(config)
        s = series_name.strip().lower()
        if s in store.by_series_slug:
            return RedirectResponse(store.by_series_slug[s].url, status_code=301)
        return _not_found(req, "That series could not be found.")

    @rt("/blog/posts/{legacy_path:path}")
    def legacy_quarto_redirect(req, legacy_path: str):
        store = get_store(config)
        target = store.resolve_legacy_quarto(legacy_path)
        if not target:
            return _not_found(req, "That archived article URL could not be matched.")
        return RedirectResponse(target, status_code=301)

    # ------------------------------------------------------------------
    # Series Detail, Series Posts, and Standalone Posts (with aliases!)
    # ------------------------------------------------------------------

    @rt("/blog/series/{series_slug}")
    @rt("/blog/series/{series_slug}/")
    def series_detail(req, series_slug: str):
        store = get_store(config)
        s = store.by_series_slug.get(series_slug)
        if not s:
            return _not_found(req, "That series could not be found.")
        hdrs = page_meta_tags(
            title=s.title,
            description=s.description or f"{len(s.items)} posts in {s.title}.",
            path=s.url,
            config=config,
            image=s.cover_url,
        )
        body = Div(
            Div(
                Div(A("← All Series", href="/blog/series"), cls="article-breadcrumb"),
                H1(s.title, cls="page-title"),
                P(s.description, cls="page-subtitle") if s.description else "",
                cls="page-header",
            ),
            Div(*[post_card(p) for p in s.items], cls="post-list"),
        )
        return (*hdrs, body)

    @rt("/blog/series/{series_slug}/{post_slug}")
    @rt("/blog/series/{series_slug}/{post_slug}/")
    def series_post(req, series_slug: str, post_slug: str):
        store = get_store(config)
        item = store.by_series_item.get((series_slug, post_slug))
        if not item:
            return _not_found(req, "That series post could not be found.")
        s = store.by_series_slug.get(series_slug)
        rendered = render_item(item, static_img_dir)
        return render_item_page(item, rendered, series=s, config=config)

    @rt("/blog/{post_slug}")
    @rt("/blog/{post_slug}/")
    def standalone_post(req, post_slug: str):
        store = get_store(config)
        if post_slug in store.by_post_alias:
            return RedirectResponse(store.by_post_alias[post_slug].url, status_code=301)
        item = store.by_post_slug.get(post_slug)
        if not item:
            return _not_found(req, "That article could not be found.")
        rendered = render_item(item, static_img_dir)
        return render_item_page(item, rendered, config=config)

    return app
