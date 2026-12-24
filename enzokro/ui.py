"""Elevated editorial UI components for enzokro.dev."""

from __future__ import annotations

import datetime
import re
from typing import Any
from urllib.parse import quote

from fasthtml.common import (
    A,
    Article,
    Aside,
    Body,
    Button,
    Details,
    Div,
    Figure,
    Footer,
    H1,
    H2,
    H3,
    Head,
    Header,
    Html,
    Iframe,
    Img,
    Input,
    Li,
    Main,
    Nav,
    NotStr,
    Ol,
    P,
    Section,
    Span,
    Summary,
    Ul,
    to_xml,
)
from starlette.responses import HTMLResponse

from enzokro.config import DEFAULT_CONFIG, SiteConfig
from enzokro.feeds import absolute_url, page_meta_tags
from enzokro.models import ContentItem, RenderedContent, SeriesInfo, TocItem


def site_header(
    current_path: str = "/",
    config: SiteConfig = DEFAULT_CONFIG,
    *,
    show_explorations: bool = True,
) -> Header:
    def _nav_cls(prefix: str, *, exclude: str = "") -> str:
        active = current_path == prefix or (prefix != "/" and current_path.startswith(prefix))
        if exclude and current_path.startswith(exclude):
            active = False
        return "nav-pill active" if active else "nav-pill"

    links: list[Any] = [
        A("Articles", href="/blog", cls=_nav_cls("/blog", exclude="/blog/series")),
        A("Series", href="/blog/series", cls=_nav_cls("/blog/series")),
    ]
    if show_explorations or current_path.startswith("/explorations"):
        links.append(A("Explorations", href="/explorations", cls=_nav_cls("/explorations")))
    links.append(
        Button(
            "☾",
            id="theme-toggle-btn",
            type="button",
            cls="theme-toggle",
            aria_label="Toggle color theme",
        )
    )

    return Header(
        Div(
            A(
                Img(src="/static/img/logo.png", alt="Chris Kroenke logo", width="32", height="32"),
                Span(config.site_name),
                href="/",
                cls="site-brand",
            ),
            Nav(*links, cls="site-nav-links", aria_label="Primary navigation"),
            cls="site-nav-inner",
        ),
        cls="site-header",
    )


def site_footer(config: SiteConfig = DEFAULT_CONFIG, *, show_explorations: bool = True) -> Footer:
    year = datetime.date.today().year
    footer_items: list[Any] = [
        A("Articles", href="/blog"),
        A("Series", href="/blog/series"),
    ]
    if show_explorations:
        footer_items.append(A("Explorations", href="/explorations"))
    footer_items.append(A("GitHub", href=config.github_url, target="_blank", rel="noopener noreferrer"))

    return Footer(
        Div(
            Span(f"© {year} {config.site_name} · Built with FastHTML"),
            Div(*footer_items, cls="footer-links"),
            cls="site-footer-inner",
        ),
        cls="site-footer",
    )


def main_layout(
    content: Any,
    req: Any = None,
    config: SiteConfig = DEFAULT_CONFIG,
    *,
    show_explorations: bool = True,
) -> Div:
    path = req.url.path if req is not None and hasattr(req, "url") else "/"
    return Div(
        Div(id="reading-progress", cls="reading-progress"),
        site_header(path, config, show_explorations=show_explorations),
        Main(content, cls="site-main"),
        site_footer(config, show_explorations=show_explorations),
        cls="site-shell",
    )


def post_card(item: ContentItem) -> A:
    thumb = (
        Div(
            Img(
                src=item.cover_url,
                alt=f"Cover image for {item.title}",
                cls="post-thumb",
                width="184",
                height="120",
                loading="lazy",
                decoding="async",
            ),
            cls="post-thumb-wrap",
        )
        if item.cover_url
        else ""
    )

    badges: list[Any] = []
    if item.status:
        badges.append(Span(item.status.upper(), cls=f"status-badge status-{item.status}"))

    meta_bits: list[Any] = [
        *badges,
        Span(item.formatted_date, cls="meta-item"),
        Span(f"{item.reading_minutes} min read", cls="meta-item"),
    ]
    if item.format == "html":
        meta_bits.append(Span("Interactive", cls="format-chip"))
    if item.is_series:
        meta_bits.append(Span(item.series_title, cls="meta-item"))

    tags_row = (
        Div(*[Span(f"#{t}", cls="card-tag") for t in item.tags[:3]], cls="post-card-tags")
        if item.tags
        else ""
    )

    search_blob = " ".join([item.title, item.description, item.series_title, *item.tags]).lower()

    return A(
        Div(
            thumb,
            Div(
                Div(*meta_bits, cls="post-card-meta"),
                H3(item.title, cls="post-card-title"),
                P(item.description, cls="post-card-desc") if item.description else "",
                tags_row,
            ),
            cls="post-card-grid" if item.cover_url else "post-card-grid no-thumb",
        ),
        href=item.url,
        cls="post-card-link",
        data_search=search_blob,
    )


def series_card(series: SeriesInfo) -> Article:
    banner = (
        Div(
            Img(
                src=series.cover_url,
                alt=f"{series.title} illustration",
                cls="series-banner",
                loading="lazy",
                decoding="async",
            ),
            cls="series-banner-wrap",
        )
        if series.cover_url
        else ""
    )
    def _fmt_part_title(t: str) -> str:
        # Prevent orphan part numbers like "Pt.\n3" on narrow columns
        return re.sub(r"\b(Pt\.|Part)\s+(\d+)", "\\1\u00a0\\2", t)

    return Article(
        banner,
        Div(
            H3(series.title, cls="series-title"),
            P(
                f"{len(series.items)} parts" + (f" · {series.description}" if series.description else ""),
                cls="series-desc",
            ),
            Ol(*[Li(A(_fmt_part_title(p.title), href=p.url)) for p in series.items], cls="series-post-list"),
            A("Explore Series →", href=series.url, cls="btn-primary-link"),
            cls="series-body",
        ),
        cls="series-card",
    )


def series_navigation(item: ContentItem, series: SeriesInfo | None) -> Div | None:
    if not series or not series.items:
        return None
    idx = next((i for i, p in enumerate(series.items) if p.slug == item.slug), -1)
    if idx == -1:
        return None

    prev_el = (
        A(f"← {series.items[idx - 1].title}", href=series.items[idx - 1].url, cls="series-nav-prev")
        if idx > 0
        else Span("", cls="series-nav-prev")
    )
    next_el = (
        A(f"{series.items[idx + 1].title} →", href=series.items[idx + 1].url, cls="series-nav-next")
        if idx < len(series.items) - 1
        else Span("", cls="series-nav-next")
    )
    return Div(
        Div(
            Span(f"Series · {series.title}", cls="series-nav-label"),
            Span(f"Part {idx + 1} of {len(series.items)}", cls="series-nav-part"),
            cls="series-nav-top",
        ),
        Div(prev_el, A("All parts", href=series.url, cls="series-nav-all"), next_el, cls="series-nav-links"),
        cls="series-nav-card",
    )


def _toc_list(toc_items: list[TocItem]) -> Ul:
    return Ul(
        *[
            Li(A(t.text, href=f"#{t.anchor}", cls="toc-link"), cls=f"toc-item level-{t.level}")
            for t in toc_items
        ],
        cls="toc-list",
    )


def share_bar(item: ContentItem, config: SiteConfig = DEFAULT_CONFIG) -> Div:
    full_url = absolute_url(item.url, config)
    q_url = quote(full_url, safe="")
    q_title = quote(item.title, safe="")
    hn_share = f"https://news.ycombinator.com/submitlink?u={q_url}&t={q_title}"
    source_url = f"{config.repo_url}/blob/{config.default_branch}/{item.repo_rel_path}"

    return Div(
        Span("Share & Source", cls="share-label"),
        Div(
            Button("Copy link", type="button", cls="share-btn", data_copy_url=full_url),
            A("Submit to HN", href=hn_share, target="_blank", rel="noopener noreferrer", cls="share-btn"),
            A("View source", href=source_url, target="_blank", rel="noopener noreferrer", cls="share-btn"),
            cls="share-actions",
        ),
        cls="share-bar",
    )


def render_item_page(
    item: ContentItem,
    rendered: RenderedContent,
    *,
    series: SeriesInfo | None = None,
    config: SiteConfig = DEFAULT_CONFIG,
) -> tuple:
    show_toc = item.toc and not rendered.is_raw_html and len(rendered.toc) >= 3

    if item.kind == "series" and series:
        crumb = Div(A(f"← {series.title}", href=series.url), cls="article-breadcrumb")
    elif item.kind == "exploration":
        crumb = Div(A("← Explorations", href="/explorations"), cls="article-breadcrumb")
    else:
        crumb = Div(A("← All Articles", href="/blog"), cls="article-breadcrumb")

    meta_bits: list[Any] = [
        Span(item.author, cls="meta-item"),
        Span(item.formatted_date, cls="meta-item"),
        Span(f"{rendered.reading_minutes} min read", cls="meta-item"),
    ]
    if item.date_modified and item.date_modified > item.date:
        mod_str = item.date_modified.strftime("%b %d, %Y").replace(" 0", " ")
        meta_bits.append(Span(f"Updated {mod_str}", cls="meta-updated"))
    if item.status:
        meta_bits.append(Span(item.status.upper(), cls=f"status-badge status-{item.status}"))

    tags_el = (
        Div(*[A(t, href=f"/blog?tag={t}", cls="tag-pill") for t in item.tags], cls="article-tags-row")
        if item.tags
        else ""
    )

    s_nav_top = series_navigation(item, series)
    s_nav_bottom = series_navigation(item, series)

    mobile_toc = (
        Details(Summary("On this page"), _toc_list(rendered.toc), cls="toc-mobile")
        if show_toc
        else ""
    )
    desktop_toc = (
        Aside(
            P("On this page", cls="toc-title"),
            _toc_list(rendered.toc),
            cls="toc-sidebar",
            aria_label="Table of contents",
        )
        if show_toc
        else ""
    )

    if rendered.is_raw_html:
        raw_url = f"/explorations/{item.slug}/raw"
        content_block = Section(
            Div(
                A("Open full screen ↗", href=raw_url, target="_blank", rel="noopener noreferrer", cls="btn-primary-link"),
                cls="raw-html-toolbar",
            ),
            Iframe(src=raw_url, title=item.title, cls="raw-html-frame", loading="lazy"),
            cls="raw-html-stage",
        )
    else:
        content_block = Article(NotStr(rendered.html), cls="article-prose", data_article="true")

    comments_el = (
        Section(
            H2("Comments", cls="comments-heading"),
            Div(id="utterances-container", data_repo=config.comments_repo),
            P(
                "Comments are powered by GitHub Issues. ",
                A(
                    "Join the discussion on GitHub →",
                    href=f"https://github.com/{config.comments_repo}/issues",
                    target="_blank",
                    rel="noopener noreferrer",
                ),
                id="comments-fallback",
                cls="comments-fallback",
            ),
            cls="comments-section",
        )
        if config.comments_repo
        else ""
    )

    show_cover = bool(item.cover_url) and not rendered.is_raw_html and (item.cover_url not in rendered.html)
    cover_el = (
        Figure(
            Img(
                src=item.cover_url,
                alt=f"Illustration for {item.title}",
                cls="article-cover-img",
                decoding="async",
            ),
            cls="article-cover",
        )
        if show_cover
        else ""
    )

    article_col = Div(
        crumb,
        Div(
            H1(item.title, cls="article-title"),
            P(item.subtitle or item.description, cls="article-subtitle") if (item.subtitle or item.description) else "",
            Div(*meta_bits, cls="article-meta-row"),
            tags_el,
            cls="article-header",
        ),
        s_nav_top or "",
        cover_el,
        mobile_toc,
        content_block,
        s_nav_bottom or "",
        share_bar(item, config),
        comments_el,
    )

    hdrs = page_meta_tags(
        title=item.title,
        description=item.description or item.subtitle or config.description,
        path=item.url,
        config=config,
        image=item.og_image_path,
        og_type="article",
        published_date=item.date,
        modified_date=item.date_modified,
        author=item.author,
        tags=item.tags,
    )

    layout = Div(
        Div(
            article_col,
            desktop_toc,
            cls="article-layout" if show_toc else "article-layout no-toc",
        ),
        cls="article-shell",
    )
    return (*hdrs, layout)


def search_bar() -> Div:
    return Div(
        Input(
            id="article-search",
            type="search",
            placeholder="Filter articles by title, topic, or tag…",
            aria_label="Filter articles",
            cls="search-input",
            autocomplete="off",
        ),
        Span("/", cls="search-kbd", title="Press / to search"),
        cls="search-wrap",
    )


def not_found_response(
    app: Any,
    req: Any = None,
    message: str = "We couldn't find that page.",
    config: SiteConfig = DEFAULT_CONFIG,
    *,
    show_explorations: bool = True,
) -> HTMLResponse:
    hdrs = page_meta_tags("Page Not Found", message, "/404", config=config, noindex=True)
    body = Div(
        H1("404", cls="page-title"),
        P(message, cls="page-subtitle"),
        Div(
            A("← Back to Articles", href="/blog", cls="btn-primary-link"),
            style="margin-top: 1.5rem; display: flex; justify-content: center;",
        ),
        cls="not-found-box",
    )
    app_hdrs = getattr(app, "hdrs", ()) or ()
    doc = Html(
        Head(*app_hdrs, *hdrs),
        Body(main_layout(body, req, config, show_explorations=show_explorations)),
        lang="en",
    )
    return HTMLResponse("<!doctype html>\n" + to_xml(doc), status_code=404)
