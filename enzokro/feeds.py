"""XML sitemap, robots.txt, search index, and OpenGraph SEO helpers."""

from __future__ import annotations

import datetime
import json
import xml.etree.ElementTree as ET
from typing import Iterable

from fasthtml.common import Link, Meta, Title

from enzokro.config import DEFAULT_CONFIG, SiteConfig
from enzokro.models import ContentItem, SeriesInfo


def absolute_url(path: str, config: SiteConfig = DEFAULT_CONFIG) -> str:
    base = config.site_url.rstrip("/")
    if not path:
        return base + "/"
    if path.startswith(("http://", "https://")):
        return path
    return f"{base}/{path.lstrip('/')}"


def page_meta_tags(
    title: str,
    description: str,
    path: str,
    *,
    config: SiteConfig = DEFAULT_CONFIG,
    image: str = "",
    og_type: str = "website",
    published_date: datetime.date | None = None,
    modified_date: datetime.date | None = None,
    author: str | None = None,
    tags: Iterable[str] = (),
    noindex: bool = False,
) -> list:
    canonical = absolute_url(path, config)
    full_title = title if config.site_name in title else f"{title} — {config.site_name}"
    desc = (description or config.description).strip()
    img_url = absolute_url(image or "/static/img/avatar.png", config)
    author_name = author or config.author

    hdrs = [
        Title(full_title),
        Meta(name="description", content=desc),
        Meta(name="author", content=author_name),
        Link(rel="canonical", href=canonical),
        # OpenGraph
        Meta(property="og:site_name", content=config.site_name),
        Meta(property="og:type", content=og_type),
        Meta(property="og:title", content=title),
        Meta(property="og:description", content=desc),
        Meta(property="og:url", content=canonical),
        Meta(property="og:image", content=img_url),
        # Social preview card
        Meta(name="twitter:card", content="summary_large_image"),
        Meta(name="twitter:title", content=title),
        Meta(name="twitter:description", content=desc),
        Meta(name="twitter:image", content=img_url),
    ]

    if noindex:
        hdrs.append(Meta(name="robots", content="noindex, nofollow"))

    if og_type == "article":
        if published_date:
            hdrs.append(Meta(property="article:published_time", content=published_date.isoformat()))
        if modified_date:
            hdrs.append(Meta(property="article:modified_time", content=modified_date.isoformat()))
        hdrs.append(Meta(property="article:author", content=author_name))
        for tag in tags:
            hdrs.append(Meta(property="article:tag", content=tag))

    return hdrs


def build_search_index(items: Iterable[ContentItem]) -> str:
    sorted_items = sorted(items, key=lambda p: (p.date, p.slug), reverse=True)
    payload = [
        {
            "title": it.title,
            "description": it.description,
            "url": it.url,
            "kind": it.kind,
            "series": it.series_title,
            "date": it.formatted_date,
            "iso_date": it.iso_date,
            "reading_minutes": it.reading_minutes,
            "tags": list(it.tags),
        }
        for it in sorted_items
    ]
    return json.dumps(payload, ensure_ascii=False)


def build_sitemap(
    items: Iterable[ContentItem],
    series_list: Iterable[SeriesInfo],
    config: SiteConfig = DEFAULT_CONFIG,
) -> str:
    urlset = ET.Element("urlset", {"xmlns": "http://www.sitemaps.org/schemas/sitemap/0.9"})
    all_items = list(items)
    latest = max((p.last_modified for p in all_items), default=datetime.date.today())

    for static_path, prio in (("/", "1.0"), ("/blog", "0.9"), ("/blog/series", "0.8"), ("/explorations", "0.8")):
        el = ET.SubElement(urlset, "url")
        ET.SubElement(el, "loc").text = absolute_url(static_path, config)
        ET.SubElement(el, "lastmod").text = latest.isoformat()
        ET.SubElement(el, "priority").text = prio

    for s in series_list:
        el = ET.SubElement(urlset, "url")
        ET.SubElement(el, "loc").text = absolute_url(s.url, config)
        ET.SubElement(el, "lastmod").text = s.last_modified.isoformat()
        ET.SubElement(el, "priority").text = "0.7"

    for item in all_items:
        el = ET.SubElement(urlset, "url")
        ET.SubElement(el, "loc").text = absolute_url(item.url, config)
        ET.SubElement(el, "lastmod").text = item.last_modified.isoformat()
        ET.SubElement(el, "priority").text = "0.8" if item.kind in ("post", "exploration") else "0.7"

    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(urlset, encoding="unicode")


def build_robots_txt(config: SiteConfig = DEFAULT_CONFIG) -> str:
    return f"User-agent: *\nAllow: /\n\nSitemap: {absolute_url('/sitemap.xml', config)}\n"
