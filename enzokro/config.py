"""Central site configuration and environment helpers."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class SiteConfig:
    root_dir: Path = ROOT_DIR
    site_name: str = "Chris Kroenke"
    author: str = "Chris Kroenke"
    tagline: str = "Research Engineer · Applied ML, Signal Processing & Agentic Systems"
    description: str = "Notes, notebooks, and explorations on applied ML, signal processing, and agentic systems."
    github_url: str = "https://github.com/enzokro"
    repo_url: str = "https://github.com/enzokro/cck-blog"
    default_branch: str = "main"

    @property
    def content_dir(self) -> Path:
        return self.root_dir / "content"

    @property
    def static_dir(self) -> Path:
        return self.root_dir / "static"

    @property
    def about_path(self) -> Path:
        return self.content_dir / "about.md"

    @property
    def site_url(self) -> str:
        return os.getenv("SITE_URL", "https://enzokro.dev").rstrip("/")

    @property
    def comments_repo(self) -> str:
        return os.getenv("COMMENTS_REPO", "enzokro/chaski_comments").strip()

    @property
    def theme_name(self) -> str:
        return os.getenv("THEME", "slate")


DEFAULT_CONFIG = SiteConfig()
