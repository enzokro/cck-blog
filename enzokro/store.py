"""Unified content store for posts, series, explorations, drafts, and legacy redirects."""

from __future__ import annotations

import datetime
import functools
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from execnb.nbio import read_nb

from enzokro.config import DEFAULT_CONFIG, SiteConfig
from enzokro.models import ContentFormat, ContentItem, ContentKind, SeriesInfo
from enzokro.render import (
    DIRECTIVE_RE,
    estimate_words,
    extract_directives,
    is_hidden_code_cell,
    parse_frontmatter,
    slugify,
)

DATE_PREFIX_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})[_-](.+)$")
NUM_PREFIX_RE = re.compile(r"^(\d+)[_-](.+)$")
HEADING_RE = re.compile(r"^\s*#{1,2}\s+(.+)$", re.MULTILINE)

# Backwards-compatible map for legacy FastHTML ?fpath= URLs -> canonical URL
LEGACY_FPATH_MAP: dict[str, str] = {
    "blog/000_merge_n_BSTs/merge_n_BSTs.ipynb": "/blog/merge-n-bsts",
    "blog/001_minimal_diffusion/minimal_diffusion.ipynb": "/blog/minimal-diffusion",
    "blog/002_pytorch_slerp/pytorch_slerp.ipynb": "/blog/pytorch-slerp",
    "blog/003_spec_norms/spec_norms.ipynb": "/blog/spec-norms",
    "blog/004_rayleigh_init/rayleigh_init.ipynb": "/blog/rayleigh-init",
    "blog/005_llm_prompt_tips/llm_prompt_tips.ipynb": "/blog/llm-prompt-tips",
    "blog/006_llms_sequence_learners/llms_sequence_learners.ipynb": "/blog/llms-sequence-learners",
    "blog/007_fine_tune_encoders/fine_tune_encoders.ipynb": "/blog/fine-tune-encoders",
    "blog/008_long_late_chunking/long_late_chunking.ipynb": "/blog/long-late-chunking",
    "blog/009_llm_agents/llm_agents.ipynb": "/blog/llm-agents",
    "blog/010_true_llm_dialogues/true_llm_dialogues.ipynb": "/blog/true-llm-dialogues",
    "blog/011_llm_animal_evals/llm_animal_evals.ipynb": "/blog/llm-animal-evals",
    "blog/012_helix_orchestrator/helix_orchestrator.ipynb": "/blog/verified-learning",
    "blog/series/llms-course/00_overview/overview.ipynb": "/blog/series/llms-course/overview",
    "blog/series/llms-course/01_env/env.ipynb": "/blog/series/llms-course/env",
    "blog/series/llms-course/02_nbdev/nbdev.ipynb": "/blog/series/llms-course/nbdev",
    "blog/series/llms-course/03_hf_nlp_models/hf_nlp_models.ipynb": "/blog/series/llms-course/hf-nlp-models",
    "blog/series/llms-course/04_llama/llama.ipynb": "/blog/series/llms-course/llama",
    "blog/series/llms-course/05_rag/rag.ipynb": "/blog/series/llms-course/rag",
    "blog/series/guidance-expts/guidance-expts-1/guidance-expts-1.ipynb": "/blog/series/guidance-expts/guidance-expts-1",
    "blog/series/guidance-expts/guidance-expts-2/guidance-expts-2.ipynb": "/blog/series/guidance-expts/guidance-expts-2",
    "blog/series/guidance-expts/guidance-expts-3/guidance-expts-3.ipynb": "/blog/series/guidance-expts/guidance-expts-3",
    "blog/series/guidance-expts/guidance-expts-4/guidance-expts-4.ipynb": "/blog/series/guidance-expts/guidance-expts-4",
    "blog/series/guidance-expts/guidance-expts-5/guidance-expts-5.ipynb": "/blog/series/guidance-expts/guidance-expts-5",
    "blog/series/guidance-expts/guidance-expts-6/guidance-expts-6.ipynb": "/blog/series/guidance-expts/guidance-expts-6",
    "blog/series/guidance-expts/guidance-expts-7/guidance-expts-7.ipynb": "/blog/series/guidance-expts/guidance-expts-7",
    "blog/series/guidance-expts/guidance-expts-8/guidance-expts-8.ipynb": "/blog/series/guidance-expts/guidance-expts-8",
    "blog/series/guidance-expts/sd-v2-schedules-1/sd-v2-schedules-1.ipynb": "/blog/series/guidance-expts/sd-v2-schedules-1",
}

# Backwards-compatible map for legacy Quarto / chaski /blog/posts/... URLs
LEGACY_QUARTO_MAP: dict[str, str] = {
    "2022-08-20-spec-norms": "/blog/spec-norms",
    "2022-09-01-rayleigh-init": "/blog/rayleigh-init",
    "2022-11-08-merge-n-bsts": "/blog/merge-n-bsts",
    "2022-11-16-pytorch-slerp": "/blog/pytorch-slerp",
    "2022-11-20-minimal-diffusion": "/blog/minimal-diffusion",
    "2023-04-17-llm-prompt-tips": "/blog/llm-prompt-tips",
    "2022-11-15-guidance-expts-1": "/blog/series/guidance-expts/guidance-expts-1",
    "2022-11-15-guidance-expts-2": "/blog/series/guidance-expts/guidance-expts-2",
    "2022-11-20-guidance-expts-2": "/blog/series/guidance-expts/guidance-expts-2",
    "2022-11-21-guidance-expts-2": "/blog/series/guidance-expts/guidance-expts-2",
    "2022-11-15-guidance-expts-3": "/blog/series/guidance-expts/guidance-expts-3",
    "2022-11-21-guidance-expts-3": "/blog/series/guidance-expts/guidance-expts-3",
    "2022-11-15-guidance-expts-4": "/blog/series/guidance-expts/guidance-expts-4",
    "2022-11-23-guidance-expts-4": "/blog/series/guidance-expts/guidance-expts-4",
    "2022-11-15-guidance-expts-5": "/blog/series/guidance-expts/guidance-expts-5",
    "2022-11-24-guidance-expts-5": "/blog/series/guidance-expts/guidance-expts-5",
    "2022-11-24-guidance-expts-6": "/blog/series/guidance-expts/guidance-expts-6",
    "2022-11-25-guidance-expts-7": "/blog/series/guidance-expts/guidance-expts-7",
    "2022-11-26-guidance-expts-8": "/blog/series/guidance-expts/guidance-expts-8",
    "2022-11-28-sd-v2-schedules-1": "/blog/series/guidance-expts/sd-v2-schedules-1",
    "fractal-llms/00-overview": "/blog/series/llms-course/overview",
    "fractal-llms/2023-09-25-overview": "/blog/series/llms-course/overview",
    "fractal-llms/01-env": "/blog/series/llms-course/env",
    "fractal-llms/2023-10-05-session-0-env": "/blog/series/llms-course/env",
    "fractal-llms/2023-10-05-session_0_env": "/blog/series/llms-course/env",
    "2023-10-05-session_0_env": "/blog/series/llms-course/env",
    "fractal-llms/02-nbdev": "/blog/series/llms-course/nbdev",
    "fractal-llms/2023-09-27-session-1-nbdev": "/blog/series/llms-course/nbdev",
    "fractal-llms/2023-09-27-session_1_nbdev": "/blog/series/llms-course/nbdev",
    "2023-09-27-session_1_nbdev": "/blog/series/llms-course/nbdev",
    "2023-09-27-part_1_nbdev": "/blog/series/llms-course/nbdev",
    "fractal-llms/03-hf-nlp-models": "/blog/series/llms-course/hf-nlp-models",
    "fractal-llms/03-mlc": "/blog/series/llms-course/hf-nlp-models",
    "fractal-llms/2023-10-07-session-2-mlc": "/blog/series/llms-course/hf-nlp-models",
    "fractal-llms/2023-10-07-session_2_mlc": "/blog/series/llms-course/hf-nlp-models",
    "fractal-llms/2023-10-07-session_3_mlc": "/blog/series/llms-course/hf-nlp-models",
    "2023-10-07-session_3_mlc": "/blog/series/llms-course/hf-nlp-models",
    "fractal-llms/04-llama": "/blog/series/llms-course/llama",
    "fractal-llms/2023-10-14-session-3-llama": "/blog/series/llms-course/llama",
    "fractal-llms/2023-10-14-session_3_llama": "/blog/series/llms-course/llama",
    "fractal-llms/05-rag": "/blog/series/llms-course/rag",
    "fractal-llms/2023-10-20-session-5-text-data-qa": "/blog/series/llms-course/rag",
}


def parse_date(raw: Any, fallback: datetime.date | None = None) -> datetime.date:
    default = fallback or datetime.date(1970, 1, 1)
    if isinstance(raw, datetime.datetime):
        return raw.date()
    if isinstance(raw, datetime.date):
        return raw
    if not raw:
        return default
    s = str(raw).strip().strip("'\"")
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%Y/%m/%d", "%m-%d-%Y"):
        try:
            return datetime.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    try:
        return datetime.date.fromisoformat(s[:10])
    except ValueError:
        return default


TAG_ALIASES: dict[str, str] = {
    "llm": "LLMs",
}


def normalize_tags(meta: dict[str, Any]) -> tuple[str, ...]:
    raw: list[str] = []
    for k in ("tags", "categories"):
        v = meta.get(k)
        if not v:
            continue
        if isinstance(v, str):
            raw.extend(x.strip() for x in v.split(","))
        elif isinstance(v, (list, tuple)):
            raw.extend(str(x).strip() for x in v)
    seen: set[str] = set()
    out: list[str] = []
    for item in raw:
        if not item or (item.startswith("_") and item.endswith("_")):
            continue
        canonical = TAG_ALIASES.get(item.lower(), item)
        low = canonical.lower()
        if low not in seen:
            seen.add(low)
            out.append(canonical)
    return tuple(out)


def _clean_excerpt(text: str) -> str:
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith(("#", "![", "<", "```", "|", "---", "#|")):
            continue
        s = re.sub(r"^>\s*", "", s)
        s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
        s = re.sub(r"[*_`]", "", s).strip()
        if len(s) >= 20:
            return (s[:197].rsplit(" ", 1)[0] + "...") if len(s) > 200 else s
    return ""


def _split_folder_name(name: str) -> tuple[str, datetime.date | None, int]:
    """Extract (clean_slug, optional_date, numeric_order) from folder or stem name."""
    dm = DATE_PREFIX_RE.match(name)
    if dm:
        return slugify(dm.group(2)), parse_date(dm.group(1)), 9999
    nm = NUM_PREFIX_RE.match(name)
    if nm:
        return slugify(nm.group(2)), None, int(nm.group(1))
    return slugify(name), None, 9999


def _find_entry_file(bundle_dir: Path) -> tuple[Path, ContentFormat] | None:
    """Discover the primary content file inside a bundle directory."""
    # Prefer index.md / index.ipynb / index.html, then named files
    for fname, fmt in (
        ("index.md", "markdown"),
        ("index.ipynb", "notebook"),
        ("index.html", "html"),
    ):
        cand = bundle_dir / fname
        if cand.is_file():
            return cand, fmt

    for ext, fmt in ((".md", "markdown"), (".ipynb", "notebook"), (".html", "html")):
        for f in sorted(bundle_dir.glob(f"*{ext}")):
            fl = f.name.lower()
            if fl.startswith((".", "_", "old_")) or fl == "readme.md" or "checkpoint" in fl:
                continue
            return f, fmt
    return None


def _extract_source_meta(source_path: Path, fmt: ContentFormat, bundle_dir: Path) -> tuple[dict[str, Any], str, str, int]:
    """Return (meta_dict, inferred_title, excerpt, reading_minutes)."""
    if fmt == "html":
        meta_file = bundle_dir / "meta.yaml"
        meta: dict[str, Any] = {}
        if meta_file.is_file():
            try:
                loaded = yaml.safe_load(meta_file.read_text(encoding="utf-8", errors="replace"))
                if isinstance(loaded, dict):
                    meta = loaded
            except Exception:
                meta = {}
        raw = source_path.read_text(encoding="utf-8", errors="replace")
        m_title = re.search(r"<title>(.*?)</title>", raw, re.IGNORECASE | re.DOTALL)
        inferred = m_title.group(1).strip() if m_title else ""
        return meta, inferred, "", max(1, round(estimate_words(raw) / 220))

    if fmt == "markdown":
        raw = source_path.read_text(encoding="utf-8", errors="replace")
        meta, body = parse_frontmatter(raw)
        m_h = HEADING_RE.search(body)
        inferred = m_h.group(1).strip() if m_h else ""
        excerpt = _clean_excerpt(body)
        return meta, inferred, excerpt, max(1, round(estimate_words(body) / 220))

    # Notebook
    nb = read_nb(source_path)
    if not nb.cells:
        return {}, "", "", 1
    first_src = nb.cells[0].source or ""
    meta, remainder = parse_frontmatter(first_src)
    inferred = ""
    excerpt = ""
    word_count = 0
    start_idx = 1 if meta else 0

    for cell in nb.cells[start_idx:]:
        ctype = cell.get("cell_type")
        src = cell.source or ""
        if ctype == "markdown":
            first_line = next((ln.strip() for ln in src.splitlines() if ln.strip()), "")
            if DIRECTIVE_RE.match(first_line) and "hide" in first_line.lower():
                continue
            if not inferred:
                m_h = HEADING_RE.search(src)
                if m_h:
                    inferred = m_h.group(1).strip()
            if not excerpt:
                excerpt = _clean_excerpt(src)
            word_count += estimate_words(src)
        elif ctype == "code":
            directives = extract_directives(cell)
            if not is_hidden_code_cell(directives):
                word_count += max(0, len(src.split()) // 3)
    if not excerpt and remainder:
        excerpt = _clean_excerpt(remainder)
    return meta, inferred, excerpt, max(1, round(word_count / 220))


def _resolve_cover_url(
    raw_cover: Any,
    bundle_dir: Path,
    bundle_key: str,
    static_img_dir: Path,
) -> tuple[str, str]:
    """Return (cover_url, raw_filename). Auto-detects cover.* if not specified."""
    s = str(raw_cover or "").strip()
    if s.startswith("_") and s.endswith("_"):
        s = ""

    if s:
        if s.startswith(("http://", "https://", "/")):
            return s, s
        # Check inside bundle directly or by basename
        for rel in (s, Path(s).name):
            cand = (bundle_dir / rel).resolve()
            if cand.is_file() and cand.is_relative_to(bundle_dir.resolve()):
                rel_posix = cand.relative_to(bundle_dir.resolve()).as_posix()
                return f"/media/{bundle_key}/{rel_posix}", rel_posix
        if (static_img_dir / Path(s).name).is_file():
            return f"/static/img/{Path(s).name}", Path(s).name
        return "", s

    # Auto-detect conventional cover.{png,jpg,jpeg,webp,svg} inside bundle
    for ext in ("png", "jpg", "jpeg", "webp", "svg"):
        cand = bundle_dir / f"cover.{ext}"
        if cand.is_file():
            return f"/media/{bundle_key}/cover.{ext}", f"cover.{ext}"
    return "", ""


def _build_item(
    *,
    kind: ContentKind,
    bundle_dir: Path,
    source_path: Path,
    fmt: ContentFormat,
    name_hint: str,
    root_dir: Path,
    static_img_dir: Path,
    series_slug: str | None = None,
    series_title: str = "",
) -> ContentItem | None:
    slug_guess, date_from_name, num_order = _split_folder_name(name_hint)
    try:
        meta, inferred_title, excerpt, reading_minutes = _extract_source_meta(source_path, fmt, bundle_dir)
    except Exception:
        return None

    slug = slugify(str(meta.get("slug"))) if meta.get("slug") else slug_guess
    if kind == "post":
        bundle_key = f"posts/{slug}"
    elif kind == "series" and series_slug:
        bundle_key = f"series/{series_slug}/{slug}"
    elif kind == "exploration":
        bundle_key = f"explorations/{slug}"
    else:
        bundle_key = f"drafts/{slug}"

    title = str(meta.get("title") or inferred_title or slug.replace("-", " ").title()).strip()
    subtitle = str(meta.get("subtitle") or "").strip()

    raw_desc = str(meta.get("description") or "").strip()
    if not raw_desc or (raw_desc.startswith("_") and raw_desc.endswith("_")):
        description = excerpt
    else:
        description = raw_desc

    author = str(meta.get("author") or "Chris Kroenke").strip()
    if author.lower() == "enzokro":
        author = "Chris Kroenke"

    mtime_ns = source_path.stat().st_mtime_ns
    fallback_date = date_from_name or datetime.date.fromtimestamp(source_path.stat().st_mtime)
    pub_date = parse_date(meta.get("date"), fallback=fallback_date)
    mod_raw = meta.get("date-modified") or meta.get("date_modified")
    mod_date = parse_date(mod_raw) if mod_raw else None
    if mod_date == datetime.date(1970, 1, 1):
        mod_date = None

    raw_draft = meta.get("draft", kind == "draft")
    draft = (str(raw_draft).lower() == "true") if isinstance(raw_draft, str) else bool(raw_draft)
    if kind == "draft":
        draft = True

    raw_toc = meta.get("toc", fmt != "html")
    toc = (str(raw_toc).lower() != "false") if isinstance(raw_toc, str) else bool(raw_toc)

    raw_aliases = meta.get("aliases") or []
    if isinstance(raw_aliases, str):
        raw_aliases = [raw_aliases]
    aliases = tuple(slugify(str(a)) for a in raw_aliases if str(a).strip())

    raw_order = meta.get("series_order")
    try:
        series_order = int(raw_order) if raw_order is not None else num_order
    except (ValueError, TypeError):
        series_order = num_order

    cover_url, cover_file = _resolve_cover_url(meta.get("image") or meta.get("cover"), bundle_dir, bundle_key, static_img_dir)
    status = str(meta.get("status") or "").strip().lower()

    try:
        repo_rel = source_path.relative_to(root_dir).as_posix()
    except ValueError:
        repo_rel = source_path.name

    return ContentItem(
        kind=kind,
        slug=slug,
        bundle_key=bundle_key,
        bundle_dir=bundle_dir,
        source_path=source_path,
        repo_rel_path=repo_rel,
        title=title,
        subtitle=subtitle,
        description=description,
        author=author,
        date=pub_date,
        date_modified=mod_date,
        tags=normalize_tags(meta),
        aliases=aliases,
        cover_url=cover_url,
        cover_file=cover_file,
        draft=draft,
        toc=toc,
        format=fmt,
        status=status,
        series=series_slug,
        series_title=series_title,
        series_order=series_order,
        reading_minutes=reading_minutes,
        mtime_ns=mtime_ns,
    )


def _content_signature(content_dir: Path) -> tuple[tuple[str, int], ...]:
    sig: list[tuple[str, int]] = []
    if not content_dir.exists():
        return ()
    for sub_name in ("posts", "series", "explorations", "drafts"):
        sub = content_dir / sub_name
        if not sub.exists():
            continue
        try:
            sig.append((sub_name, sub.stat().st_mtime_ns))
        except OSError:
            continue
        for p in sorted(sub.rglob("*")):
            if any(part.startswith(".") or part.startswith("_") for part in p.relative_to(sub).parts):
                continue
            if p.is_file() and p.suffix.lower() in (".md", ".ipynb", ".html", ".yaml", ".yml"):
                try:
                    sig.append((p.relative_to(content_dir).as_posix(), p.stat().st_mtime_ns))
                except OSError:
                    continue
    about = content_dir / "about.md"
    if about.is_file():
        sig.append(("about.md", about.stat().st_mtime_ns))
    return tuple(sig)


@dataclass
class ContentStore:
    posts: tuple[ContentItem, ...]
    series: tuple[SeriesInfo, ...]
    explorations: tuple[ContentItem, ...]
    drafts: tuple[ContentItem, ...]
    all_published: tuple[ContentItem, ...]
    by_post_slug: dict[str, ContentItem]
    by_post_alias: dict[str, ContentItem]
    by_series_slug: dict[str, SeriesInfo]
    by_series_item: dict[tuple[str, str], ContentItem]
    by_exploration_slug: dict[str, ContentItem]
    by_draft_slug: dict[str, ContentItem]
    by_bundle_key: dict[str, ContentItem]
    post_tags: tuple[tuple[str, int], ...]
    legacy_image_paths: dict[str, Path]

    def resolve_legacy_fpath(self, fpath: str) -> str | None:
        if not fpath:
            return None
        cleaned = fpath.strip().replace("\\", "/")
        while cleaned.startswith("./"):
            cleaned = cleaned[2:]
        cleaned = cleaned.lstrip("/")
        return LEGACY_FPATH_MAP.get(cleaned)

    def resolve_legacy_quarto(self, legacy_path: str) -> str | None:
        cleaned = legacy_path.strip().strip("/").lower()
        if cleaned.endswith("/index.html"):
            cleaned = cleaned[: -len("/index.html")]
        elif cleaned.endswith(".html"):
            cleaned = cleaned[: -len(".html")]
        if "https://" in cleaned:
            cleaned = cleaned.split("https://", 1)[0].strip("/")

        if cleaned in LEGACY_QUARTO_MAP:
            return LEGACY_QUARTO_MAP[cleaned]

        no_date = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", cleaned)
        cand_slug = slugify(no_date)
        if cand_slug in self.by_post_slug:
            return self.by_post_slug[cand_slug].url
        if cand_slug in self.by_post_alias:
            return self.by_post_alias[cand_slug].url
        for (_, p_slug), item in self.by_series_item.items():
            if p_slug == cand_slug:
                return item.url
        return None


def _scan_collection(
    collection_dir: Path,
    kind: ContentKind,
    root_dir: Path,
    static_img_dir: Path,
    include_drafts: bool,
) -> list[ContentItem]:
    items: list[ContentItem] = []
    if not collection_dir.is_dir():
        return items

    for entry in sorted(collection_dir.iterdir()):
        if entry.name.startswith((".", "_")):
            continue
        if entry.is_dir():
            found = _find_entry_file(entry)
            if not found:
                continue
            src_path, fmt = found
            item = _build_item(
                kind=kind,
                bundle_dir=entry,
                source_path=src_path,
                fmt=fmt,
                name_hint=entry.name,
                root_dir=root_dir,
                static_img_dir=static_img_dir,
            )
        elif entry.is_file() and entry.suffix.lower() in (".md", ".ipynb", ".html"):
            if entry.name.lower() == "readme.md":
                continue
            fmt_map: dict[str, ContentFormat] = {".md": "markdown", ".ipynb": "notebook", ".html": "html"}
            item = _build_item(
                kind=kind,
                bundle_dir=collection_dir,
                source_path=entry,
                fmt=fmt_map[entry.suffix.lower()],
                name_hint=entry.stem,
                root_dir=root_dir,
                static_img_dir=static_img_dir,
            )
        else:
            continue

        if item and (include_drafts or not item.draft or kind == "draft"):
            items.append(item)
    return items


@functools.lru_cache(maxsize=6)
def _load_store_cached(
    content_dir_str: str,
    root_dir_str: str,
    static_img_dir_str: str,
    include_drafts: bool,
    _sig: tuple[tuple[str, int], ...],
) -> ContentStore:
    content_dir = Path(content_dir_str)
    root_dir = Path(root_dir_str)
    static_img_dir = Path(static_img_dir_str)

    # 1. Posts
    posts_list = _scan_collection(content_dir / "posts", "post", root_dir, static_img_dir, include_drafts)
    posts_list.sort(key=lambda p: (p.date, p.slug), reverse=True)

    # 2. Explorations
    exp_list = _scan_collection(content_dir / "explorations", "exploration", root_dir, static_img_dir, include_drafts)
    exp_list.sort(key=lambda p: (p.date, p.slug), reverse=True)

    # 3. Drafts
    drafts_list = (
        _scan_collection(content_dir / "drafts", "draft", root_dir, static_img_dir, include_drafts=True)
        if include_drafts
        else []
    )
    drafts_list.sort(key=lambda p: (p.mtime_ns, p.slug), reverse=True)

    # 4. Series
    series_infos: list[SeriesInfo] = []
    series_root = content_dir / "series"
    if series_root.is_dir():
        for sdir in sorted(series_root.iterdir()):
            if not sdir.is_dir() or sdir.name.startswith((".", "_")):
                continue
            s_slug = slugify(sdir.name)
            s_meta: dict[str, Any] = {}
            s_yaml = sdir / "series.yaml"
            if s_yaml.is_file():
                try:
                    loaded = yaml.safe_load(s_yaml.read_text(encoding="utf-8", errors="replace"))
                    if isinstance(loaded, dict):
                        s_meta = loaded
                except Exception:
                    s_meta = {}
            s_title = str(s_meta.get("title") or s_slug.replace("-", " ").title()).strip()
            s_desc = str(s_meta.get("description") or "").strip()
            s_order = int(s_meta.get("order", 999))

            parts: list[ContentItem] = []
            for entry in sorted(sdir.iterdir()):
                if entry.name.startswith((".", "_")) or entry.name in ("series.yaml", "series.yml"):
                    continue
                if entry.is_dir():
                    found = _find_entry_file(entry)
                    if not found:
                        continue
                    src_path, fmt = found
                    item = _build_item(
                        kind="series",
                        bundle_dir=entry,
                        source_path=src_path,
                        fmt=fmt,
                        name_hint=entry.name,
                        root_dir=root_dir,
                        static_img_dir=static_img_dir,
                        series_slug=s_slug,
                        series_title=s_title,
                    )
                    if item and (include_drafts or not item.draft):
                        parts.append(item)

            parts.sort(key=lambda p: (p.series_order, p.date, p.slug))
            if not parts:
                continue

            # Resolve series cover image
            cover_url = ""
            raw_cover = str(s_meta.get("cover") or "").strip()
            if raw_cover:
                cover_path = (sdir / raw_cover).resolve()
                if cover_path.is_file():
                    # Match against part bundle
                    for p in parts:
                        if cover_path.is_relative_to(p.bundle_dir.resolve()):
                            rel = cover_path.relative_to(p.bundle_dir.resolve()).as_posix()
                            cover_url = f"/media/{p.bundle_key}/{rel}"
                            break
            if not cover_url:
                cover_url = next((p.cover_url for p in parts if p.cover_url), "")

            series_infos.append(
                SeriesInfo(
                    slug=s_slug,
                    title=s_title,
                    description=s_desc,
                    cover_url=cover_url,
                    order=s_order,
                    items=tuple(parts),
                    dir_path=sdir,
                )
            )
    series_infos.sort(key=lambda s: (s.order, s.slug))

    # Build lookup tables
    all_published_list: list[ContentItem] = list(posts_list) + list(exp_list)
    for s in series_infos:
        all_published_list.extend(s.items)

    by_post_slug = {p.slug: p for p in posts_list}
    by_post_alias: dict[str, ContentItem] = {}
    for p in posts_list:
        for a in p.aliases:
            if a and a not in by_post_slug:
                by_post_alias[a] = p

    by_series_slug = {s.slug: s for s in series_infos}
    by_series_item = {(s.slug, p.slug): p for s in series_infos for p in s.items}
    by_exploration_slug = {e.slug: e for e in exp_list}
    by_draft_slug = {d.slug: d for d in drafts_list}

    by_bundle_key: dict[str, ContentItem] = {}
    for item in all_published_list + drafts_list:
        by_bundle_key[item.bundle_key] = item

    # Tag counts across standalone posts
    tag_counts: dict[str, int] = defaultdict(int)
    tag_display: dict[str, str] = {}
    for p in posts_list:
        for t in p.tags:
            tl = t.lower()
            tag_counts[tl] += 1
            tag_display.setdefault(tl, t)
    post_tags = tuple(
        sorted(((tag_display[k], c) for k, c in tag_counts.items()), key=lambda x: (-x[1], x[0].lower()))
    )

    # Backwards-compatible image basename index for legacy /blog/static/imgs/<name> links
    legacy_image_paths: dict[str, Path] = {}
    img_exts = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}
    for item in all_published_list:
        if item.bundle_dir.is_dir():
            for f in item.bundle_dir.iterdir():
                if f.is_file() and f.suffix.lower() in img_exts:
                    legacy_image_paths.setdefault(f.name, f)

    return ContentStore(
        posts=tuple(posts_list),
        series=tuple(series_infos),
        explorations=tuple(exp_list),
        drafts=tuple(drafts_list),
        all_published=tuple(all_published_list),
        by_post_slug=by_post_slug,
        by_post_alias=by_post_alias,
        by_series_slug=by_series_slug,
        by_series_item=by_series_item,
        by_exploration_slug=by_exploration_slug,
        by_draft_slug=by_draft_slug,
        by_bundle_key=by_bundle_key,
        post_tags=post_tags,
        legacy_image_paths=legacy_image_paths,
    )


def get_store(
    config: SiteConfig = DEFAULT_CONFIG,
    *,
    content_dir: Path | None = None,
    include_drafts: bool = False,
) -> ContentStore:
    cdir = (content_dir or config.content_dir).resolve()
    sig = _content_signature(cdir)
    return _load_store_cached(
        str(cdir),
        str(config.root_dir.resolve()),
        str((config.static_dir / "img").resolve()),
        include_drafts,
        sig,
    )
