"""Authoring & publishing CLI: `uv run blog new | publish | list | check | dev`."""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import sys
from pathlib import Path

from enzokro.config import DEFAULT_CONFIG, SiteConfig
from enzokro.render import FRONTMATTER_RE, render_item, slugify
from enzokro.store import get_store


def _blank_notebook(frontmatter: str, intro_md: str) -> str:
    nb = {
        "cells": [
            {"cell_type": "raw", "id": "frontmatter", "metadata": {}, "source": frontmatter},
            {"cell_type": "markdown", "id": "intro", "metadata": {}, "source": intro_md},
        ],
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": "3.12.0"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    return json.dumps(nb, indent=1, ensure_ascii=False) + "\n"


def _make_frontmatter(
    title: str,
    *,
    date_str: str,
    draft: bool,
    tags: list[str],
    status: str = "",
) -> str:
    tag_lines = "".join(f"  - {t}\n" for t in tags) if tags else "  - notes\n"
    status_line = f'status: "{status}"\n' if status else ""
    return (
        "---\n"
        f'title: "{title}"\n'
        "author: Chris Kroenke\n"
        f'date: "{date_str}"\n'
        f"draft: {'true' if draft else 'false'}\n"
        'description: ""\n'
        f"{status_line}"
        "toc: true\n"
        "tags:\n"
        f"{tag_lines}"
        "---"
    )


def cmd_list(config: SiteConfig) -> int:
    store = get_store(config, include_drafts=True)
    print(f"Published Posts ({len(store.posts)}):")
    for p in store.posts:
        print(f"  {p.iso_date}  {p.url:<40}  {p.title}")

    print(f"\nSeries ({len(store.series)}):")
    for s in store.series:
        print(f"  {s.url:<40}  {s.title} ({len(s.items)} parts)")

    print(f"\nExplorations ({len(store.explorations)}):")
    if not store.explorations:
        print("  (none yet — run: uv run blog new exploration \"My Idea\")")
    for e in store.explorations:
        badge = f" [{e.status}]" if e.status else ""
        print(f"  {e.iso_date}  {e.url:<40}  {e.title}{badge}")

    print(f"\nDrafts ({len(store.drafts)}):")
    if not store.drafts:
        print("  (none)")
    for d in store.drafts:
        print(f"  {d.slug:<32}  ({d.format})  {d.title}")
    return 0


def cmd_new(args: argparse.Namespace, config: SiteConfig) -> int:
    today = datetime.date.today().isoformat()
    slug = slugify(args.slug or args.title)
    tags = [t.strip() for t in (args.tags or "").split(",") if t.strip()]

    if args.kind == "series":
        target = config.content_dir / "series" / slug
        if target.exists():
            print(f"Error: series directory already exists: {target}", file=sys.stderr)
            return 1
        target.mkdir(parents=True, exist_ok=True)
        desc = args.description or f"A multi-part series on {args.title}."
        (target / "series.yaml").write_text(
            f'title: "{args.title}"\ndescription: "{desc}"\norder: 10\n',
            encoding="utf-8",
        )
        print(f"Created series: {target.relative_to(config.root_dir)}")
        print(f"Add parts in folders like {target.relative_to(config.root_dir)}/01-intro/index.md")
        return 0

    if args.draft:
        target = config.content_dir / "drafts" / slug
    elif args.kind == "exploration":
        target = config.content_dir / "explorations" / slug
    else:
        target = config.content_dir / "posts" / f"{today}-{slug}"

    if target.exists():
        print(f"Error: bundle already exists: {target}", file=sys.stderr)
        return 1
    target.mkdir(parents=True, exist_ok=True)

    fmt = args.format
    status = "active" if args.kind == "exploration" else ""
    fm = _make_frontmatter(args.title, date_str=today, draft=args.draft, tags=tags, status=status)

    if fmt == "html":
        (target / "meta.yaml").write_text(
            f'title: "{args.title}"\nauthor: Chris Kroenke\ndate: "{today}"\n'
            f"draft: {'true' if args.draft else 'false'}\n"
            'description: ""\nstatus: "active"\ntags:\n' + ("".join(f"  - {t}\n" for t in tags) or "  - interactive\n"),
            encoding="utf-8",
        )
        out_file = target / "index.html"
        out_file.write_text(
            f"<!doctype html>\n<html lang=\"en\">\n<head><meta charset=\"utf-8\"><title>{args.title}</title></head>\n"
            f"<body><h1>{args.title}</h1><p>Interactive exploration goes here.</p></body>\n</html>\n",
            encoding="utf-8",
        )
    elif fmt == "nb":
        out_file = target / "index.ipynb"
        out_file.write_text(_blank_notebook(fm, "## Introduction\n\nStart writing here.\n"), encoding="utf-8")
    else:
        out_file = target / "index.md"
        out_file.write_text(f"{fm}\n\n## Introduction\n\nStart writing here.\n", encoding="utf-8")

    print(f"Created {args.kind} bundle: {out_file.relative_to(config.root_dir)}")
    if args.draft:
        print(f"Draft saved internally (not exposed on the web). Publish when ready: uv run blog publish {slug}")
    else:
        dest_url = f"/explorations/{slug}" if args.kind == "exploration" else f"/blog/{slug}"
        print(f"Preview locally with: uv run blog dev  ->  http://localhost:8080{dest_url}")
    return 0


def _update_frontmatter_for_publish(source_path: Path, today: str) -> None:
    if source_path.suffix == ".md":
        raw = source_path.read_text(encoding="utf-8")
        if FRONTMATTER_RE.match(raw):
            updated = re.sub(r"(?m)^draft:\s*true\s*$", "draft: false", raw)
            if re.search(r"(?m)^date:", updated):
                updated = re.sub(r"(?m)^date:.*$", f'date: "{today}"', updated, count=1)
            else:
                updated = updated.replace("---\n", f'---\ndate: "{today}"\n', 1)
            source_path.write_text(updated, encoding="utf-8")
        else:
            m = re.search(r"^\s*#\s+(.+)$", raw, re.MULTILINE)
            title = m.group(1).strip() if m else source_path.parent.name.replace("-", " ").title()
            fm = _make_frontmatter(title, date_str=today, draft=False, tags=[])
            source_path.write_text(f"{fm}\n\n{raw}", encoding="utf-8")
    elif source_path.suffix == ".ipynb":
        nb = json.loads(source_path.read_text(encoding="utf-8"))
        if nb.get("cells"):
            c0 = nb["cells"][0]
            src = "".join(c0["source"]) if isinstance(c0["source"], list) else c0["source"]
            if FRONTMATTER_RE.match(src):
                src = re.sub(r"(?m)^draft:\s*true\s*$", "draft: false", src)
                if re.search(r"(?m)^date:", src):
                    src = re.sub(r"(?m)^date:.*$", f'date: "{today}"', src, count=1)
                c0["source"] = src
            else:
                title = source_path.parent.name.replace("-", " ").title()
                fm = _make_frontmatter(title, date_str=today, draft=False, tags=[])
                nb["cells"].insert(0, {"cell_type": "raw", "id": "frontmatter", "metadata": {}, "source": fm})
            source_path.write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def cmd_publish(args: argparse.Namespace, config: SiteConfig) -> int:
    store = get_store(config, include_drafts=True)
    slug = slugify(args.slug)
    item = store.by_draft_slug.get(slug)
    if not item:
        print(f"Error: draft '{slug}' not found in content/drafts/.", file=sys.stderr)
        return 1

    today = datetime.date.today().isoformat()
    if args.target == "exploration":
        dest = config.content_dir / "explorations" / slug
        live_url = f"/explorations/{slug}"
    else:
        dest = config.content_dir / "posts" / f"{today}-{slug}"
        live_url = f"/blog/{slug}"

    if dest.exists():
        print(f"Error: destination already exists: {dest}", file=sys.stderr)
        return 1

    shutil.move(str(item.bundle_dir), str(dest))
    moved_source = dest / item.source_path.name
    _update_frontmatter_for_publish(moved_source, today)

    print(f"Published '{slug}' -> {dest.relative_to(config.root_dir)}")
    print(f"Live route: {live_url}")
    print("Run `uv run blog check` to validate before pushing.")
    return 0


def cmd_check(config: SiteConfig) -> int:
    store = get_store(config, include_drafts=True)
    errors: list[str] = []
    warnings: list[str] = []

    seen_urls: dict[str, str] = {}
    static_img_dir = config.static_dir / "img"

    for item in store.all_published:
        if item.url in seen_urls:
            errors.append(f"Duplicate URL {item.url}: {seen_urls[item.url]} and {item.repo_rel_path}")
        seen_urls[item.url] = item.repo_rel_path

        if item.cover_file and not item.cover_url:
            errors.append(f"Missing cover image '{item.cover_file}' in {item.repo_rel_path}")
        if not item.description:
            warnings.append(f"No description/excerpt for {item.repo_rel_path}")
        if item.date.year < 2000:
            warnings.append(f"Missing/invalid date for {item.repo_rel_path}")

        try:
            rendered = render_item(item, static_img_dir)
            if not rendered.html.strip():
                errors.append(f"Empty rendered HTML for {item.repo_rel_path}")
            # Verify no raw directive leaks
            if "#|echo:" in rendered.html or "#| hide" in rendered.html:
                errors.append(f"Leaked #| directive in {item.repo_rel_path}")
        except Exception as exc:
            errors.append(f"Render failed for {item.repo_rel_path}: {exc}")

    print(
        f"Checked {len(store.posts)} posts, {len(store.series)} series "
        f"({sum(len(s.items) for s in store.series)} parts), "
        f"{len(store.explorations)} explorations, {len(store.drafts)} drafts."
    )
    for w in warnings:
        print(f"  WARN: {w}")
    for e in errors:
        print(f"  ERROR: {e}", file=sys.stderr)

    if errors:
        print(f"\nFAIL: {len(errors)} error(s) found.", file=sys.stderr)
        return 1
    print("OK: All published content validated cleanly.")
    return 0


def cmd_dev(args: argparse.Namespace) -> int:
    os.environ["RELOAD"] = "true"
    os.environ["PORT"] = str(args.port)
    from fasthtml.common import serve

    print(f"Starting enzokro.dev local dev server on http://{args.host}:{args.port}")
    serve(appname="main", app="app", host=args.host, port=args.port, reload=True)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="blog", description="Authoring & publishing CLI for enzokro.dev")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="List posts, series, explorations, and drafts")
    sub.add_parser("check", help="Validate frontmatter, assets, slugs, and render every published item")

    p_dev = sub.add_parser("dev", help="Run local dev server with live reload")
    p_dev.add_argument("--port", type=int, default=8080)
    p_dev.add_argument("--host", default="127.0.0.1")

    p_new = sub.add_parser("new", help="Scaffold a new post, exploration, or series")
    p_new.add_argument("kind", choices=["post", "exploration", "series"])
    p_new.add_argument("title", help="Human title")
    p_new.add_argument("--slug", default="", help="Override generated slug")
    p_new.add_argument("--format", choices=["md", "nb", "html"], default="md")
    p_new.add_argument("--draft", action="store_true", help="Create inside content/drafts/")
    p_new.add_argument("--tags", default="", help="Comma-separated tags")
    p_new.add_argument("--description", default="", help="Optional description (for series)")

    p_pub = sub.add_parser("publish", help="Promote a draft from content/drafts/ to published")
    p_pub.add_argument("slug", help="Draft slug to publish")
    p_pub.add_argument("--as", dest="target", choices=["post", "exploration"], default="post")

    return p


def main(argv: list[str] | None = None, config: SiteConfig = DEFAULT_CONFIG) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.cmd == "list":
        return cmd_list(config)
    if args.cmd == "check":
        return cmd_check(config)
    if args.cmd == "new":
        return cmd_new(args, config)
    if args.cmd == "publish":
        return cmd_publish(args, config)
    if args.cmd == "dev":
        return cmd_dev(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
