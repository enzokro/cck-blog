"""Markdown, Jupyter Notebook, and Interactive HTML rendering with co-located assets & TOC."""

from __future__ import annotations

import base64
import functools
import hashlib
import re
import struct
from collections import defaultdict
from pathlib import Path
from typing import Any

import lxml.html
import mistletoe
import yaml
from execnb.nbio import read_nb
from fastcore.ansi import ansi2html
from monsterui.all import apply_classes, franken_class_map, get_franken_renderer

from enzokro.models import ContentItem, RenderedContent, TocItem

DIRECTIVE_RE = re.compile(r"^#\s*\|\s*(.+)$")
FRONTMATTER_RE = re.compile(r"^\s*---\s*\n(.*?)\n---\s*(?:\n|$)", re.DOTALL)
NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
HTML_TAG_RE = re.compile(r"<[^>]+>")
CALLOUT_RE = re.compile(
    r"^:{3,}\s*\{\.callout-([a-zA-Z]+)(?:[^}]*?title=[\"']([^\"']+)[\"'])?[^}]*\}\s*\n(.*?)\n:{3,}\s*$",
    re.MULTILINE | re.DOTALL,
)
INLINE_MATH_RE = re.compile(r"\$\$(.+?)\$\$|\$([^$\n]+?)\$", re.DOTALL)
BOX_DRAWING_CHARS = frozenset("┌┐└┘├┤┬┴┼─│═║╔╗╚╝╠╣╦╩╬→←↑↓")

CALLOUT_DEFAULT_TITLES: dict[str, str] = {
    "note": "Note",
    "tip": "Tip",
    "warning": "Warning",
    "important": "Important",
    "caution": "Caution",
}


def _image_dimensions(raw: bytes, ext: str = "") -> tuple[int, int] | None:
    """Parse intrinsic (width, height) from PNG or JPEG header bytes without external deps."""
    if len(raw) >= 24 and raw[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", raw[16:24])
        if w > 0 and h > 0:
            return w, h
    if len(raw) >= 4 and raw[:2] == b"\xff\xd8":
        i = 2
        n = len(raw)
        while i + 4 < n:
            if raw[i] != 0xFF:
                i += 1
                continue
            while i < n and raw[i] == 0xFF:
                i += 1
            if i >= n:
                break
            marker = raw[i]
            i += 1
            if marker in (0xD8, 0xD9) or (0xD0 <= marker <= 0xD7):
                continue
            if i + 2 > n:
                break
            seg_len = struct.unpack(">H", raw[i : i + 2])[0]
            if seg_len < 2 or i + seg_len > n:
                break
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                if i + 7 <= n:
                    h, w = struct.unpack(">HH", raw[i + 3 : i + 7])
                    if w > 0 and h > 0:
                        return w, h
                break
            i += seg_len
    return None


def _clean_math_for_toc(text: str) -> str:
    """Convert raw LaTeX delimiters in headings to crisp plain text for TOC labels."""
    if "$" not in text:
        return text

    def _repl(m: re.Match[str]) -> str:
        expr = (m.group(1) or m.group(2) or "").strip()
        expr = re.sub(r"\\text\{([^}]*)\}", r"\1", expr)
        expr = re.sub(r"\\(?:mathbf|mathrm|mathit|mathcal|mathbb)\{([^}]*)\}", r"\1", expr)
        expr = re.sub(r"_\{([^}]*)\}", r"_\1", expr)
        expr = re.sub(r"\^\{([^}]*)\}", r"^\1", expr)
        expr = expr.replace("\\", "")
        return expr.strip()

    cleaned = INLINE_MATH_RE.sub(_repl, text)
    return " ".join(cleaned.split()).strip()

# Semantic class map applied to Mistletoe HTML
CLASS_MAP = franken_class_map.copy()
CLASS_MAP.update(
    {
        "h1": "cck-h2",
        "h2": "cck-h2",
        "h3": "cck-h3",
        "h4": "cck-h4",
        "p": "cck-p",
        "a": "cck-link",
        "ul": "cck-ul",
        "ol": "cck-ol",
        "li": "cck-li",
        "blockquote": "cck-blockquote",
        "pre": "cck-pre",
        "code": "cck-inline-code",
        "pre code": "cck-code-block",
        "table": "cck-table",
        "th": "cck-th",
        "td": "cck-td",
        "hr": "cck-hr",
        "img": "cck-img",
    }
)


def slugify(text: str) -> str:
    s = text.strip().lower().replace("_", "-")
    s = NON_ALNUM_RE.sub("-", s).strip("-")
    return s or "section"


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    m = FRONTMATTER_RE.match(text)
    if not m:
        return {}, text
    try:
        meta = yaml.safe_load(m.group(1)) or {}
        if not isinstance(meta, dict):
            meta = {}
    except Exception:
        meta = {}
    return meta, text[m.end() :]


def extract_directives(cell: Any) -> dict[str, list[str]]:
    """Parse Quarto / nbdev directives (#| or # |) from the top of a cell."""
    directives: dict[str, list[str]] = {}
    src = getattr(cell, "source", "") or ""
    for line in src.splitlines():
        m = DIRECTIVE_RE.match(line)
        if not m:
            if line.strip() == "":
                continue
            break
        body = m.group(1).strip()
        if ":" in body:
            key, val = body.split(":", 1)
            directives[key.strip().lower() + ":"] = [val.strip().lower()]
        else:
            flag = body.split()[0].strip().lower()
            directives[flag] = ["true"]
    return directives


def strip_directive_lines(source: str) -> str:
    lines = source.splitlines()
    idx = 0
    while idx < len(lines):
        if DIRECTIVE_RE.match(lines[idx]):
            idx += 1
        elif idx > 0 and lines[idx].strip() == "":
            idx += 1
        else:
            break
    return "\n".join(lines[idx:])


def is_hidden_code_cell(directives: dict[str, list[str]]) -> bool:
    return "hide" in directives or directives.get("include:") == ["false"]


def estimate_words(text: str) -> int:
    cleaned = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    cleaned = HTML_TAG_RE.sub(" ", cleaned)
    return len(cleaned.split())


def _render_md_raw(md_text: str) -> str:
    renderer = get_franken_renderer(None)
    raw_html = mistletoe.markdown(md_text, renderer)
    return apply_classes(raw_html, CLASS_MAP)


def _preprocess_callouts(md_text: str) -> str:
    """Convert Quarto fenced callouts (:::: {.callout-note} ... ::::) into semantic HTML."""
    if ":::" not in md_text or ".callout-" not in md_text:
        return md_text

    def _replace(m: re.Match[str]) -> str:
        ctype = m.group(1).lower()
        title = (m.group(2) or CALLOUT_DEFAULT_TITLES.get(ctype, ctype.title())).strip()
        body_md = m.group(3).strip()
        body_html = _render_md_raw(body_md) if body_md else ""
        return (
            f'\n<aside class="callout callout-{ctype}" role="note">'
            f'<div class="callout-title">{title}</div>'
            f'<div class="callout-body">{body_html}</div>'
            f"</aside>\n"
        )

    return CALLOUT_RE.sub(_replace, md_text)


def render_markdown_fragment(md_text: str) -> str:
    if not md_text or not md_text.strip():
        return ""
    prepared = _preprocess_callouts(md_text)
    return _render_md_raw(prepared)


def _register_nb_image(
    b64_str: str,
    ext: str,
    media_type: str,
    bundle_key: str,
    cell_idx: int,
    out_idx: int,
    nb_assets: dict[str, tuple[bytes, str]],
    *,
    needs_light_bg: bool = False,
) -> str:
    cleaned = "".join(b64_str.split())
    try:
        raw = base64.b64decode(cleaned)
    except Exception:
        return (
            f'<img src="data:{media_type};base64,{cleaned}" '
            'loading="lazy" decoding="async" class="nb-output-img nb-light-canvas" alt="Notebook figure" />'
        )
    digest = hashlib.sha1(raw).hexdigest()[:10]
    asset_name = f"c{cell_idx}_o{out_idx}_{digest}.{ext}"
    nb_assets[asset_name] = (raw, media_type)
    dims = _image_dimensions(raw, ext)
    dim_attrs = f' width="{dims[0]}" height="{dims[1]}"' if dims else ""
    cls_str = "nb-output-img nb-light-canvas" if (needs_light_bg or ext == "png") else "nb-output-img"
    return (
        f'<img src="/media/nb/{bundle_key}/{asset_name}"{dim_attrs} '
        f'loading="lazy" decoding="async" class="{cls_str}" alt="Notebook figure" />'
    )


def _render_cell_input(
    cell: Any,
    directives: dict[str, list[str]],
    lang: str = "python",
    *,
    default_fold: bool = False,
) -> str:
    if is_hidden_code_cell(directives) or directives.get("echo:") == ["false"]:
        return ""
    code_body = strip_directive_lines(cell.source or "")
    if not code_body.strip():
        return ""
    rendered = render_markdown_fragment(f"```{lang}\n{code_body}\n```\n")
    fold_val = directives.get("code-fold:")
    should_fold = (
        fold_val == ["true"]
        or "collapse" in directives
        or (default_fold and fold_val not in (["false"], ["show"]))
    )
    if should_fold:
        return f'<details class="code-fold"><summary>Show code</summary>{rendered}</details>'
    return rendered


def _render_cell_outputs(
    cell: Any,
    directives: dict[str, list[str]],
    bundle_key: str,
    cell_idx: int,
    nb_assets: dict[str, tuple[bytes, str]],
) -> str:
    if not getattr(cell, "outputs", None):
        return ""
    if is_hidden_code_cell(directives) or directives.get("output:") == ["false"]:
        return ""

    parts: list[str] = []
    stream_lines = 0
    has_rich = False
    for out_idx, out in enumerate(cell.outputs):
        otype = out.get("output_type")
        if otype == "stream":
            if out.get("name") == "stderr" and directives.get("warning:") == ["false"]:
                continue
            raw_stream = "".join(out.get("text", []))
            stream_lines += raw_stream.count("\n") + 1
            txt = ansi2html(raw_stream)
            cls_attr = " class='stderr'" if out.get("name") != "stdout" else ""
            is_err = "<span class" in txt
            code_cls = "nohighlight hljs" if is_err else "nohighlight"
            parts.append(f"<pre{cls_attr}><code class='{code_cls}'>{txt}</code></pre>")
        elif otype in ("display_data", "execute_result"):
            data = out.get("data", {})
            out_meta = out.get("metadata") or {}
            needs_light = out_meta.get("needs_background") == "light"
            _g = lambda t: "".join(data[t]) if isinstance(data.get(t), list) else data.get(t)
            if d := _g("text/html"):
                has_rich = True
                parts.append(apply_classes(d))
            elif d := _g("image/png"):
                has_rich = True
                parts.append(
                    _register_nb_image(
                        d, "png", "image/png", bundle_key, cell_idx, out_idx, nb_assets, needs_light_bg=needs_light
                    )
                )
            elif d := _g("image/jpeg"):
                has_rich = True
                parts.append(
                    _register_nb_image(
                        d, "jpg", "image/jpeg", bundle_key, cell_idx, out_idx, nb_assets, needs_light_bg=needs_light
                    )
                )
            elif d := _g("image/svg+xml"):
                has_rich = True
                parts.append(f'<div class="nb-svg-output">{d}</div>')
            elif d := _g("text/markdown"):
                has_rich = True
                parts.append(render_markdown_fragment(d))
            elif d := _g("text/latex"):
                has_rich = True
                parts.append(f'<div class="math">$${d}$$</div>')
            elif d := _g("application/javascript"):
                has_rich = True
                parts.append(f"<script>{d}</script>")
            elif d := _g("text/plain"):
                stream_lines += d.count("\n") + 1
                parts.append(f"<pre><code class='nohighlight'>{d}</code></pre>")

    if not parts:
        return ""
    card_cls = "nb-output-card nb-stream-scroll" if (not has_rich and stream_lines > 14) else "nb-output-card"
    return f'<div class="{card_cls}">{"".join(parts)}</div>'


def _resolve_inline_image_src(src: str, bundle_dir: Path, bundle_key: str, static_img_dir: Path) -> str:
    """Resolve relative/legacy image references against the bundle first, then static/img/."""
    s = src.strip()
    if not s or s.startswith(("http://", "https://", "data:", "/media/", "/static/")):
        return s

    # Clean up legacy prefixes like ../blog/static/imgs/foo.png or static/imgs/foo.png
    candidates: list[str] = []
    clean = s.lstrip("./")
    if clean:
        candidates.append(clean)
    for prefix in ("blog/static/imgs/", "static/imgs/", "static/img/"):
        if clean.startswith(prefix):
            candidates.append(clean[len(prefix) :])
    candidates.append(Path(clean).name)

    resolved_bundle = bundle_dir.resolve()
    for rel in candidates:
        cand_path = (bundle_dir / rel).resolve()
        if cand_path.is_file() and cand_path.is_relative_to(resolved_bundle):
            rel_posix = cand_path.relative_to(resolved_bundle).as_posix()
            return f"/media/{bundle_key}/{rel_posix}"

    fname = Path(clean).name
    if (static_img_dir / fname).is_file():
        return f"/static/img/{fname}"
    if fname == "LandingPage.png" and (static_img_dir / "avatar.png").is_file():
        return "/static/img/avatar.png"

    return s


def _postprocess_html(
    raw_html: str,
    bundle_dir: Path,
    bundle_key: str,
    static_img_dir: Path,
) -> tuple[str, list[TocItem]]:
    if not raw_html.strip():
        return "", []

    wrapper = lxml.html.fragment_fromstring(raw_html, create_parent="div")

    # 1. Ensure single-<h1> page semantics (shift body headings down if <h1> present)
    if wrapper.xpath(".//h1"):
        for tag_from, tag_to in (("h5", "h6"), ("h4", "h5"), ("h3", "h4"), ("h2", "h3"), ("h1", "h2")):
            for el in wrapper.xpath(f".//{tag_from}"):
                el.tag = tag_to

    for lvl in (2, 3, 4, 5, 6):
        cls_name = f"cck-h{min(lvl, 4)}"
        for el in wrapper.xpath(f".//h{lvl}"):
            el.set("class", cls_name)

    # 2. Deterministic anchor IDs + TOC extraction (preserving math cleanly)
    toc: list[TocItem] = []
    used_ids: dict[str, int] = defaultdict(int)
    for el in wrapper.xpath(".//h2 | .//h3 | .//h4"):
        raw_text = " ".join(el.text_content().split()).strip()
        text = _clean_math_for_toc(raw_text)
        if not text:
            continue
        base_id = slugify(text)
        count = used_ids[base_id]
        used_ids[base_id] += 1
        anchor_id = base_id if count == 0 else f"{base_id}-{count}"
        el.set("id", anchor_id)

        lvl = int(el.tag[1])
        if lvl in (2, 3):
            toc.append(TocItem(level=lvl, text=text, anchor=anchor_id))

        anchor_el = lxml.html.Element(
            "a",
            attrib={
                "href": f"#{anchor_id}",
                "class": "heading-anchor",
                "aria-label": f"Link to {text}",
            },
        )
        anchor_el.text = "#"
        el.append(anchor_el)

    # 3. Remove empty <pre> blocks (e.g. stray 4-space blank lines in Markdown)
    #    and protect ASCII diagrams / untagged text blocks from highlight.js guessing
    for pre in list(wrapper.xpath(".//pre")):
        if pre.xpath("ancestor::*[contains(concat(' ', normalize-space(@class), ' '), ' nb-output-card ')]"):
            continue
        txt = pre.text_content()
        if not txt.strip():
            parent = pre.getparent()
            if parent is not None:
                parent.remove(pre)
            continue
        code_children = pre.xpath("./code")
        if code_children:
            code_el = code_children[0]
            cls_tokens = (code_el.get("class") or "").split()
            has_lang = any(t.startswith("language-") and t != "language-text" and t != "language-plain" for t in cls_tokens)
            if not has_lang:
                if "nohighlight" not in cls_tokens:
                    cls_tokens.append("nohighlight")
                    code_el.set("class", " ".join(cls_tokens))
                is_diagram = any(ch in BOX_DRAWING_CHARS for ch in txt)
                pre.set("data-block-kind", "diagram" if is_diagram else "text")

    # 4. Co-located & legacy image path rewriting + intrinsic dimensions + lazy loading
    resolved_bundle = bundle_dir.resolve()
    for img in wrapper.xpath(".//img"):
        src = img.get("src") or ""
        resolved = _resolve_inline_image_src(src, bundle_dir, bundle_key, static_img_dir)
        img.set("src", resolved)
        if not img.get("width") and not img.get("height"):
            disk_img: Path | None = None
            media_prefix = f"/media/{bundle_key}/"
            if resolved.startswith(media_prefix):
                cand = (bundle_dir / resolved[len(media_prefix) :]).resolve()
                if cand.is_file() and cand.is_relative_to(resolved_bundle):
                    disk_img = cand
            elif resolved.startswith("/static/img/"):
                cand = (static_img_dir / resolved[len("/static/img/") :]).resolve()
                if cand.is_file():
                    disk_img = cand
            if disk_img is not None:
                try:
                    dims = _image_dimensions(disk_img.read_bytes(), disk_img.suffix.lstrip(".").lower())
                    if dims:
                        img.set("width", str(dims[0]))
                        img.set("height", str(dims[1]))
                except OSError:
                    pass
        if not img.get("loading"):
            img.set("loading", "lazy")
        if not img.get("decoding"):
            img.set("decoding", "async")
        if not img.get("alt"):
            img.set("alt", "Article illustration")

    # 5. Scrollable wrappers for wide tables
    for tbl in list(wrapper.xpath(".//table")):
        parent = tbl.getparent()
        if parent is not None and "table-scroll" not in (parent.get("class") or ""):
            wrap = lxml.html.Element("div", attrib={"class": "table-scroll"})
            idx = list(parent).index(tbl)
            parent.insert(idx, wrap)
            wrap.append(tbl)

    pieces: list[str] = []
    if wrapper.text:
        pieces.append(wrapper.text)
    for child in wrapper:
        pieces.append(lxml.html.tostring(child, encoding="unicode", method="html"))
    return "".join(pieces), toc


@functools.lru_cache(maxsize=96)
def _render_cached(
    source_path_str: str,
    mtime_ns: int,
    fmt: str,
    bundle_dir_str: str,
    bundle_key: str,
    static_img_dir_str: str,
) -> RenderedContent:
    source_path = Path(source_path_str)
    bundle_dir = Path(bundle_dir_str)
    static_img_dir = Path(static_img_dir_str)
    nb_assets: dict[str, tuple[bytes, str]] = {}

    if fmt == "html":
        raw_html = source_path.read_text(encoding="utf-8", errors="replace")
        return RenderedContent(
            html=raw_html,
            toc=[],
            reading_minutes=max(1, round(estimate_words(raw_html) / 220)),
            nb_assets={},
            is_raw_html=True,
        )

    if fmt == "markdown":
        raw = source_path.read_text(encoding="utf-8", errors="replace")
        _, body = parse_frontmatter(raw)
        raw_html = render_markdown_fragment(body)
        minutes = max(1, round(estimate_words(body) / 220))
    else:
        nb = read_nb(source_path)
        blocks: list[str] = []
        word_count = 0
        # Skip cell 0 only if it contains YAML frontmatter; read document-level code-fold
        start_idx = 0
        doc_code_fold = False
        if nb.cells:
            first_src = nb.cells[0].source or ""
            if FRONTMATTER_RE.match(first_src):
                meta, _ = parse_frontmatter(first_src)
                fmt_cfg = meta.get("format")
                html_cfg = fmt_cfg.get("html") if isinstance(fmt_cfg, dict) else None
                raw_fold = (
                    html_cfg.get("code-fold")
                    if isinstance(html_cfg, dict) and "code-fold" in html_cfg
                    else meta.get("code-fold")
                )
                doc_code_fold = raw_fold is True or str(raw_fold).lower() == "true"
                start_idx = 1

        for cell_idx, cell in enumerate(nb.cells[start_idx:], start=start_idx):
            ctype = cell.get("cell_type")
            src = cell.source or ""
            if ctype == "code":
                directives = extract_directives(cell)
                if is_hidden_code_cell(directives):
                    continue
                inp = _render_cell_input(cell, directives, default_fold=doc_code_fold)
                if inp:
                    blocks.append(inp)
                    word_count += max(0, len(src.split()) // 3)
                out = _render_cell_outputs(cell, directives, bundle_key, cell_idx, nb_assets)
                if out:
                    blocks.append(out)
            elif ctype == "markdown":
                first_line = next((ln.strip() for ln in src.splitlines() if ln.strip()), "")
                if DIRECTIVE_RE.match(first_line) and "hide" in first_line.lower():
                    continue
                word_count += estimate_words(src)
                blocks.append(render_markdown_fragment(src))
            elif ctype == "raw":
                if src.strip() and not src.strip().startswith("---"):
                    blocks.append(render_markdown_fragment(src))
        raw_html = "\n".join(b for b in blocks if b)
        minutes = max(1, round(word_count / 220))

    final_html, toc = _postprocess_html(raw_html, bundle_dir, bundle_key, static_img_dir)
    return RenderedContent(html=final_html, toc=toc, reading_minutes=minutes, nb_assets=nb_assets)


def _strip_duplicate_leading_quote(html_str: str, subtitle: str) -> str:
    """Remove a leading blockquote (before body prose) if it duplicates the header subtitle."""
    if not subtitle or not html_str.strip():
        return html_str
    norm_sub = re.sub(r"\W+", " ", subtitle).strip().lower()
    if not norm_sub:
        return html_str
    wrapper = lxml.html.fragment_fromstring(html_str, create_parent="div")

    _stop = object()

    def _find_leading_quote(node: Any) -> Any:
        for child in node:
            tag = child.tag
            if tag == "div":
                found = _find_leading_quote(child)
                if found is not None:
                    return found
                continue
            if tag == "blockquote":
                return child
            if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "hr", "br"):
                continue
            # Reached body prose/code/lists before any leading blockquote
            return _stop
        return None

    target = _find_leading_quote(wrapper)
    if target is not None and target is not _stop:
        q_text = re.sub(r"\W+", " ", target.text_content()).strip().lower()
        if q_text == norm_sub:
            parent = target.getparent()
            if parent is not None:
                parent.remove(target)
                pieces: list[str] = []
                if wrapper.text:
                    pieces.append(wrapper.text)
                for child in wrapper:
                    pieces.append(lxml.html.tostring(child, encoding="unicode", method="html"))
                return "".join(pieces)
    return html_str


def render_item(item: ContentItem, static_img_dir: Path) -> RenderedContent:
    rendered = _render_cached(
        str(item.source_path),
        item.mtime_ns,
        item.format,
        str(item.bundle_dir),
        item.bundle_key,
        str(static_img_dir),
    )
    header_sub = item.subtitle or item.description
    if not rendered.is_raw_html and header_sub:
        deduped = _strip_duplicate_leading_quote(rendered.html, header_sub)
        if deduped != rendered.html:
            return RenderedContent(
                html=deduped,
                toc=rendered.toc,
                reading_minutes=rendered.reading_minutes,
                nb_assets=rendered.nb_assets,
                is_raw_html=rendered.is_raw_html,
            )
    return rendered
