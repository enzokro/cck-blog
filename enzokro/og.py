"""Dynamic branded SVG OpenGraph social cards for posts without custom cover art."""

from __future__ import annotations

import html
import textwrap

from enzokro.config import DEFAULT_CONFIG, SiteConfig
from enzokro.models import ContentItem


def render_og_svg(item: ContentItem, config: SiteConfig = DEFAULT_CONFIG) -> str:
    """Generate a crisp 1200x630 editorial SVG card for social sharing."""
    title_lines = textwrap.wrap(item.title, width=32)[:3]
    if len(title_lines) == 3 and len(item.title) > 96:
        title_lines[-1] = title_lines[-1][:29].rstrip() + "…"

    desc_text = item.description or config.description
    desc_lines = textwrap.wrap(desc_text, width=62)[:2]

    kind_label = {
        "post": "ARTICLE",
        "series": f"SERIES · {item.series_title.upper()}",
        "exploration": "EXPLORATION",
        "draft": "DRAFT",
    }.get(item.kind, "ARTICLE")

    meta_str = f"{item.formatted_date}  ·  {item.reading_minutes} min read"
    if item.tags:
        meta_str += "  ·  " + " / ".join(item.tags[:3])

    title_svg = []
    y = 225
    for line in title_lines:
        title_svg.append(
            f'<text x="88" y="{y}" fill="#f8fafc" font-family="Georgia, \'Times New Roman\', serif" '
            f'font-size="54" font-weight="700" letter-spacing="-0.8">{html.escape(line)}</text>'
        )
        y += 68

    desc_y = y + 18
    desc_svg = []
    for line in desc_lines:
        desc_svg.append(
            f'<text x="88" y="{desc_y}" fill="#94a3b8" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif" '
            f'font-size="25" font-weight="400">{html.escape(line)}</text>'
        )
        desc_y += 38

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0b1120"/>
      <stop offset="100%" stop-color="#111c33"/>
    </linearGradient>
    <linearGradient id="accent" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#3b82f6"/>
      <stop offset="100%" stop-color="#38bdf8"/>
    </linearGradient>
  </defs>
  <rect width="1200" height="630" fill="url(#bg)"/>
  <rect x="0" y="0" width="1200" height="8" fill="url(#accent)"/>
  <rect x="88" y="84" width="22" height="4" rx="2" fill="#38bdf8"/>
  <text x="124" y="92" fill="#60a5fa" font-family="ui-monospace, SFMono-Regular, Menlo, monospace"
        font-size="18" font-weight="700" letter-spacing="2.2">{html.escape(kind_label)}</text>
  {''.join(title_svg)}
  {''.join(desc_svg)}
  <line x1="88" y1="518" x2="1112" y2="518" stroke="#1e293b" stroke-width="1.5"/>
  <text x="88" y="566" fill="#e2e8f0" font-family="-apple-system, BlinkMacSystemFont, Inter, sans-serif"
        font-size="22" font-weight="600">{html.escape(config.site_name)}  ·  enzokro.dev</text>
  <text x="1112" y="566" text-anchor="end" fill="#94a3b8" font-family="ui-monospace, SFMono-Regular, Menlo, monospace"
        font-size="19">{html.escape(meta_str)}</text>
</svg>
"""
