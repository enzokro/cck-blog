"""Typed domain models for posts, series, explorations, drafts, and rendered output."""

from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

ContentKind = Literal["post", "series", "exploration", "draft"]
ContentFormat = Literal["markdown", "notebook", "html"]


@dataclass(frozen=True)
class TocItem:
    level: int
    text: str
    anchor: str


@dataclass(frozen=True)
class ContentItem:
    kind: ContentKind
    slug: str
    bundle_key: str  # e.g. "posts/verified-learning", "series/llms-course/overview"
    bundle_dir: Path
    source_path: Path
    repo_rel_path: str  # Relative POSIX path from repo root
    title: str
    subtitle: str
    description: str
    author: str
    date: datetime.date
    date_modified: datetime.date | None
    tags: tuple[str, ...]
    aliases: tuple[str, ...]
    cover_url: str  # Root-relative URL like "/media/posts/verified-learning/helix_title_image.png" or ""
    cover_file: str  # Raw image filename in frontmatter (for linter validation)
    draft: bool
    toc: bool
    format: ContentFormat
    status: str = ""  # Optional exploration badge: seedling | active | complete
    series: str | None = None
    series_title: str = ""
    series_order: int = 9999
    reading_minutes: int = 1
    mtime_ns: int = 0

    @property
    def is_series(self) -> bool:
        return self.kind == "series" and self.series is not None

    @property
    def url(self) -> str:
        if self.kind == "post":
            return f"/blog/{self.slug}"
        if self.kind == "series" and self.series:
            return f"/blog/series/{self.series}/{self.slug}"
        if self.kind == "exploration":
            return f"/explorations/{self.slug}"
        if self.kind == "draft":
            return f"/drafts/{self.slug}"
        return f"/blog/{self.slug}"

    @property
    def og_image_path(self) -> str:
        if self.cover_url:
            return self.cover_url
        return f"/og/{self.kind}/{self.slug}.svg"

    @property
    def formatted_date(self) -> str:
        return self.date.strftime("%b %d, %Y").replace(" 0", " ")

    @property
    def iso_date(self) -> str:
        return self.date.isoformat()

    @property
    def last_modified(self) -> datetime.date:
        if self.date_modified and self.date_modified > self.date:
            return self.date_modified
        return self.date


@dataclass(frozen=True)
class SeriesInfo:
    slug: str
    title: str
    description: str
    cover_url: str
    order: int
    items: tuple[ContentItem, ...]
    dir_path: Path

    @property
    def url(self) -> str:
        return f"/blog/series/{self.slug}"

    @property
    def last_modified(self) -> datetime.date:
        return max((p.last_modified for p in self.items), default=datetime.date.today())


@dataclass
class RenderedContent:
    html: str
    toc: list[TocItem] = field(default_factory=list)
    reading_minutes: int = 1
    nb_assets: dict[str, tuple[bytes, str]] = field(default_factory=dict)
    is_raw_html: bool = False
