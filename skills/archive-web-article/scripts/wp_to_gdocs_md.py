#!/usr/bin/env python3
"""Convert a published WordPress REST API post JSON into clean Markdown for Google Docs.

Subcommands:
  parse        Parse wp_post.json -> articulo.md, images_manifest.json, captions.json, quotes.json
  prepare-png  Convert downloaded images/ into lossless PNGs in imagenes_png/ -> para_gdocs.md
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse


ALLOWED_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".avif"}
NATIVE_DOCS_EXTS = {".png", ".jpg", ".jpeg", ".gif"}
SKIP_TAGS = {"button", "svg", "script", "style", "noscript"}

LABELS = {
    "en": {
        "published_in": "Published in",
        "author": "Author",
        "published": "Published",
        "last_updated": "last updated",
        "categories": "Categories",
        "tags": "Tags",
        "archived": "Archived",
        "featured_stem": "00-featured",
    },
    "es": {
        "published_in": "Publicado en",
        "author": "Autor",
        "published": "Fecha de publicación",
        "last_updated": "última actualización",
        "categories": "Categorías",
        "tags": "Etiquetas",
        "archived": "Archivado",
        "featured_stem": "00-destacada",
    },
}


def strip_wp_size_suffix(url: str) -> str:
    return re.sub(r"-\d+x\d+(?=\.[a-zA-Z0-9]+(?:\?.*)?$)", "", url)


def best_img_url(attrs: dict[str, str]) -> tuple[str, str]:
    """Return (candidate_original_url, fallback_literal_url)."""
    for key in ("data-orig-file", "data-lazy-src", "data-src"):
        val = attrs.get(key, "").strip()
        if val and not val.startswith("data:") and "s.w.org/images/core/emoji/" not in val:
            return strip_wp_size_suffix(val), val

    srcset = attrs.get("srcset", "").strip()
    if srcset:
        candidates: list[tuple[int, str]] = []
        for part in srcset.split(","):
            tokens = part.strip().split()
            if not tokens:
                continue
            u = tokens[0]
            w = 0
            if len(tokens) > 1 and tokens[1].endswith("w"):
                try:
                    w = int(tokens[1][:-1])
                except ValueError:
                    w = 0
            if not u.startswith("data:") and "s.w.org/images/core/emoji/" not in u:
                candidates.append((w, u))
        if candidates:
            candidates.sort(key=lambda x: x[0], reverse=True)
            best = candidates[0][1]
            return strip_wp_size_suffix(best), best

    src = attrs.get("src", "").strip()
    if src and not src.startswith("data:") and "s.w.org/images/core/emoji/" not in src:
        return strip_wp_size_suffix(src), src
    return "", ""


def clean_stem(url: str) -> str:
    path = urlparse(url).path
    stem = Path(path).stem
    stem = re.sub(r"-\d+x\d+$", "", stem)
    stem = re.sub(r"^\d+[_-]+", "", stem)
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", stem).strip("-")
    return stem.lower() or "imagen"


def url_ext(url: str) -> str:
    ext = Path(urlparse(url).path).suffix.lower()
    return ext if ext in ALLOWED_EXTS else ".png"


def wrap_inline(marker: str, content: str) -> str:
    """Wrap content in Markdown inline marker, keeping leading/trailing spaces outside."""
    if not content:
        return ""
    lead = content[: len(content) - len(content.lstrip())]
    trail = content[len(content.rstrip()) :]
    inner = content.strip()
    if not inner:
        return content
    return f"{lead}{marker}{inner}{marker}{trail}"


def strip_md_syntax(s: str) -> str:
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s = re.sub(r"\*([^*]+)\*", r"\1", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def repair_wp_bold_artifacts(text: str) -> str:
    """Fix common unbalanced <strong> artifacts emitted by WordPress visual editors."""
    # Example: "**foo (**[CD](url)**):**" -> "**foo ([CD](url)):**"
    text = text.replace("****", "")
    # Collapse "** [link](url)**" patterns where WordPress split a bold span around a link
    text = re.sub(r"\*\* (\[[^\]]+\]\([^)]+\))\*\*", r" \1", text)
    # Fix "**foo:**" split right before punctuation: "**foo** **:**"
    text = re.sub(r"\*\*(\s*)\*\*([:;,.!?)\]])", r"\1\2", text)
    return text


def clean_heading_text(text: str) -> str:
    """Remove redundant or unbalanced outer bold wrappers inside Markdown headings."""
    text = re.sub(r"\s+", " ", text).strip()
    # Strip full outer **...** wrapper
    m = re.fullmatch(r"\*\*(.+)\*\*", text)
    if m and "**" not in m.group(1):
        return m.group(1).strip()
    # Handle WordPress quirk like "**La solución: ... (con X**)" -> remove bold markers inside heading
    # since headings are inherently bold in Google Docs and Markdown renderers.
    if "**" in text:
        text = text.replace("**", "").strip()
    return text


def format_iso_date(iso_str: str) -> str:
    if not iso_str:
        return ""
    return iso_str.split("T", 1)[0]


class WPMarkdownConverter(HTMLParser):
    def __init__(self, manifest: list[dict], img_map: dict[str, str]):
        super().__init__(convert_charrefs=True)
        self.manifest = manifest
        self.img_map = img_map
        self.blocks: list[str] = []
        self.captions: list[str] = []
        self.quotes: list[str] = []

        self.skip_depth = 0
        self.list_stack: list[list] = []
        self.in_blockquote = False
        self.blockquote_lines: list[str] = []
        self.in_figure = False
        self.figure_images: list[tuple[str, str]] = []
        self.saved_caption = ""
        self.li_items: list[str] = []

        self.in_pre = False
        self.pre_lang = ""
        self.pre_buf: list[str] = []

        self.in_table = False
        self.table_rows: list[list[str]] = []
        self.current_row: list[str] = []

        # Stack of (kind, meta, list_of_str)
        self.buf_stack: list[tuple[str, object, list[str]]] = [("root", None, [])]

    def _emit(self, text: str) -> None:
        if self.in_pre:
            self.pre_buf.append(text)
            return
        self.buf_stack[-1][2].append(text)

    def _normalize_lines(self, raw: str) -> str:
        raw = re.sub(r"[ \t]+\n", "\n", raw)
        raw = re.sub(r"\n[ \t]+", "\n", raw)
        lines = [re.sub(r"[ \t]{2,}", " ", line).strip() for line in raw.split("\n")]
        return "\n".join(lines).strip()

    def _flush_root(self) -> None:
        text = self._normalize_lines("".join(self.buf_stack[0][2]))
        self.buf_stack[0][2].clear()
        if not text:
            return
        text = repair_wp_bold_artifacts(text)
        if self.in_blockquote:
            self.blockquote_lines.append(text)
        else:
            self.blocks.append(text)

    def _pop_matching(self, expected_kind: str):
        for i in range(len(self.buf_stack) - 1, 0, -1):
            if self.buf_stack[i][0] == expected_kind:
                return self.buf_stack.pop(i)
        return None

    def handle_starttag(self, tag: str, attrs_list: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attrs = {k: (v or "") for k, v in attrs_list}

        if self.skip_depth > 0:
            if tag in SKIP_TAGS:
                self.skip_depth += 1
            return
        if tag in SKIP_TAGS:
            self.skip_depth = 1
            return

        if tag == "pre":
            self._flush_root()
            self.in_pre = True
            self.pre_lang = ""
            self.pre_buf = []
            cls = attrs.get("class", "")
            m = re.search(r"language-([a-zA-Z0-9_+-]+)", cls)
            if m:
                self.pre_lang = m.group(1)
            return

        if self.in_pre:
            if tag == "code" and not self.pre_lang:
                cls = attrs.get("class", "")
                m = re.search(r"language-([a-zA-Z0-9_+-]+)", cls)
                if m:
                    self.pre_lang = m.group(1)
            elif tag == "br":
                self.pre_buf.append("\n")
            return

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._flush_root()
            self.buf_stack.append(("heading", int(tag[1]), []))
        elif tag == "p":
            if self.buf_stack[-1][0] == "li" and self.buf_stack[-1][2]:
                self._emit("\n")
            elif self.buf_stack[-1][0] == "root":
                self._flush_root()
        elif tag == "blockquote":
            self._flush_root()
            self.in_blockquote = True
            self.blockquote_lines = []
        elif tag == "figure":
            self._flush_root()
            self.in_figure = True
            self.figure_images = []
            self.saved_caption = ""
        elif tag == "figcaption":
            self.buf_stack.append(("figcaption", None, []))
        elif tag in ("ul", "ol"):
            if not self.list_stack:
                self._flush_root()
            elif self.buf_stack[-1][0] == "li":
                text = self._normalize_lines("".join(self.buf_stack[-1][2]))
                self.buf_stack[-1][2].clear()
                if text:
                    depth = len(self.list_stack) - 1
                    ltype, idx = self.list_stack[-1]
                    marker = f"{idx}." if ltype == "ol" else "-"
                    self.li_items.append(f"{'  ' * depth}{marker} {repair_wp_bold_artifacts(text)}")
            start = int(attrs["start"]) if attrs.get("start", "").isdigit() else 1
            self.list_stack.append([tag, start - 1])
        elif tag == "li":
            if self.list_stack:
                self.list_stack[-1][1] += 1
            self.buf_stack.append(("li", None, []))
        elif tag == "table":
            self._flush_root()
            self.in_table = True
            self.table_rows = []
        elif tag == "tr" and self.in_table:
            self.current_row = []
        elif tag in ("th", "td") and self.in_table:
            self.buf_stack.append(("cell", tag, []))
        elif tag == "br":
            self._emit(" " if self.in_table else "\n")
        elif tag == "hr":
            self._flush_root()
            self.blocks.append("---")
        elif tag in ("strong", "b"):
            self.buf_stack.append(("strong", "**", []))
        elif tag in ("em", "i"):
            self.buf_stack.append(("em", "*", []))
        elif tag == "code":
            self.buf_stack.append(("code", "`", []))
        elif tag == "a":
            self.buf_stack.append(("a", attrs.get("href", "").strip(), []))
        elif tag == "img":
            cand, fb = best_img_url(attrs)
            if not cand:
                return
            if cand in self.img_map:
                fname = self.img_map[cand]
            else:
                idx_num = len(self.manifest)
                fname = f"{idx_num:02d}-{clean_stem(cand)}{url_ext(cand)}"
                alt = attrs.get("alt", "").strip()
                self.manifest.append(
                    {
                        "index": idx_num,
                        "filename": fname,
                        "candidate_url": cand,
                        "fallback_url": fb,
                        "alt": alt,
                        "role": "content",
                    }
                )
                self.img_map[cand] = fname
            alt = attrs.get("alt", "").strip()
            if self.in_figure:
                self.figure_images.append((fname, alt))
            else:
                self._flush_root()
                self.blocks.append(f"![{alt}](imagenes/{fname})")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self.skip_depth > 0:
            if tag in SKIP_TAGS:
                self.skip_depth -= 1
            return

        if self.in_pre:
            if tag == "pre":
                code = "".join(self.pre_buf).rstrip("\n")
                max_ticks = max((len(m.group(0)) for m in re.finditer(r"`+", code)), default=0)
                fence = "`" * max(3, max_ticks + 1)
                self.blocks.append(f"{fence}{self.pre_lang}\n{code}\n{fence}")
                self.in_pre = False
                self.pre_buf = []
                self.pre_lang = ""
            return

        if tag in ("strong", "b"):
            entry = self._pop_matching("strong")
            if entry:
                self._emit(wrap_inline("**", "".join(entry[2])))
        elif tag in ("em", "i"):
            entry = self._pop_matching("em")
            if entry:
                self._emit(wrap_inline("*", "".join(entry[2])))
        elif tag == "code":
            entry = self._pop_matching("code")
            if entry:
                self._emit(wrap_inline("`", "".join(entry[2])))
        elif tag == "a":
            entry = self._pop_matching("a")
            if entry:
                href = str(entry[1])
                label = "".join(entry[2])
                if href:
                    lead = label[: len(label) - len(label.lstrip())]
                    trail = label[len(label.rstrip()) :]
                    inner = label.strip()
                    self._emit(f"{lead}[{inner}]({href}){trail}")
                else:
                    self._emit(label)
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            entry = self._pop_matching("heading")
            if entry:
                level = int(entry[1])
                text = clean_heading_text("".join(entry[2]))
                if text:
                    self.blocks.append(f"{'#' * level} {text}")
        elif tag == "p":
            if self.buf_stack[-1][0] == "root":
                self._flush_root()
        elif tag == "blockquote":
            self._flush_root()
            if self.blockquote_lines:
                raw_quote = "\n\n".join(self.blockquote_lines)
                quoted = "\n".join(
                    ("> " + line) if line else ">" for line in raw_quote.split("\n")
                )
                self.blocks.append(quoted)
                for para in self.blockquote_lines:
                    plain_q = strip_md_syntax(para)
                    if plain_q:
                        self.quotes.append(plain_q)
            self.in_blockquote = False
            self.blockquote_lines = []
        elif tag == "figcaption":
            entry = self._pop_matching("figcaption")
            cap = re.sub(r"\s+", " ", "".join(entry[2])).strip() if entry else ""
            self.saved_caption = repair_wp_bold_artifacts(cap)
        elif tag == "figure":
            cap_md = self.saved_caption
            self.saved_caption = ""
            cap_plain = strip_md_syntax(cap_md)
            if self.figure_images:
                for fname, alt in self.figure_images:
                    eff_alt = alt or cap_plain
                    block = f"![{eff_alt}](imagenes/{fname})"
                    if cap_md:
                        block += f"\n\n{cap_md}" if "**" in cap_md else f"\n*{cap_md}*"
                        if cap_plain:
                            self.captions.append(cap_plain)
                    self.blocks.append(block)
            elif cap_md:
                # Handles Gutenberg <figure class="wp-block-table"> with a <figcaption>
                self.blocks.append(cap_md if "**" in cap_md else f"*{cap_md}*")
                if cap_plain:
                    self.captions.append(cap_plain)
            self.in_figure = False
            self.figure_images = []
        elif tag == "li":
            entry = self._pop_matching("li")
            if entry:
                text = self._normalize_lines("".join(entry[2]))
                if text:
                    depth = max(0, len(self.list_stack) - 1)
                    ltype, idx = self.list_stack[-1] if self.list_stack else ("ul", 1)
                    marker = f"{idx}." if ltype == "ol" else "-"
                    self.li_items.append(f"{'  ' * depth}{marker} {repair_wp_bold_artifacts(text)}")
        elif tag in ("ul", "ol"):
            if self.list_stack:
                self.list_stack.pop()
            if not self.list_stack and self.li_items:
                self.blocks.append("\n".join(self.li_items))
                self.li_items = []
        elif tag in ("th", "td") and self.in_table:
            entry = self._pop_matching("cell")
            if entry:
                cell_text = self._normalize_lines("".join(entry[2])).replace("\n", " ")
                cell_text = cell_text.replace("|", "\\|")
                self.current_row.append(repair_wp_bold_artifacts(cell_text))
        elif tag == "tr" and self.in_table:
            if self.current_row:
                self.table_rows.append(self.current_row)
                self.current_row = []
        elif tag == "table" and self.in_table:
            if self.table_rows:
                ncols = max(len(r) for r in self.table_rows)
                norm = [r + [""] * (ncols - len(r)) for r in self.table_rows]
                lines = [
                    "| " + " | ".join(norm[0]) + " |",
                    "| " + " | ".join(["---"] * ncols) + " |",
                ]
                for row in norm[1:]:
                    lines.append("| " + " | ".join(row) + " |")
                self.blocks.append("\n".join(lines))
            self.in_table = False
            self.table_rows = []

    def handle_data(self, data: str) -> None:
        if self.skip_depth > 0:
            return
        self._emit(data.replace("\xa0", " "))


def cmd_parse(args: argparse.Namespace) -> None:
    inp = Path(args.input)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "imagenes").mkdir(exist_ok=True)

    raw = json.loads(inp.read_text(encoding="utf-8"))
    post = raw[0] if isinstance(raw, list) else raw

    title = html.unescape(post["title"]["rendered"]).strip()
    link = post.get("link", "").strip()
    date_iso = post.get("date", "")
    modified_iso = post.get("modified", "")
    emb = post.get("_embedded", {})

    author = ""
    author_list = emb.get("author", [])
    if author_list and isinstance(author_list[0], dict):
        author = (author_list[0].get("name") or "").strip()
    if not author:
        author = args.default_author

    categories: list[str] = []
    tags: list[str] = []
    for group in emb.get("wp:term", []):
        for term in group:
            tax = term.get("taxonomy")
            name = html.unescape(term.get("name", "")).strip()
            if tax == "category" and name:
                categories.append(name)
            elif tax == "post_tag" and name:
                tags.append(name)

    manifest: list[dict] = []
    img_map: dict[str, str] = {}

    labels = LABELS[args.lang]

    featured_media = emb.get("wp:featuredmedia", [])
    if featured_media and isinstance(featured_media[0], dict):
        f_url = (featured_media[0].get("source_url") or "").strip()
        f_alt = html.unescape(featured_media[0].get("alt_text") or "").strip()
        if f_url:
            fname = f"{labels['featured_stem']}{url_ext(f_url)}"
            manifest.append(
                {
                    "index": 0,
                    "filename": fname,
                    "candidate_url": strip_wp_size_suffix(f_url),
                    "fallback_url": f_url,
                    "alt": f_alt or title,
                    "role": "featured",
                }
            )
            img_map[strip_wp_size_suffix(f_url)] = fname

    conv = WPMarkdownConverter(manifest, img_map)
    conv.feed(post["content"]["rendered"])
    conv._flush_root()

    site_label = args.site_label or urlparse(link).netloc or link
    pub_date = format_iso_date(date_iso)
    mod_date = format_iso_date(modified_iso)
    archived_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    date_line = pub_date
    if mod_date and mod_date != pub_date:
        date_line += f" ({labels['last_updated']}: {mod_date})"

    header_lines = [f"# {title}", ""]
    if link:
        header_lines.append(f"- **{labels['published_in']}:** [{site_label}]({link})")
    if author:
        header_lines.append(f"- **{labels['author']}:** {author}")
    if date_line:
        header_lines.append(f"- **{labels['published']}:** {date_line}")
    if categories:
        header_lines.append(f"- **{labels['categories']}:** {', '.join(categories)}")
    if tags:
        header_lines.append(f"- **{labels['tags']}:** {', '.join(tags)}")
    header_lines.append(f"- **{labels['archived']}:** {archived_date}")
    header_lines.extend(["", "---"])

    if manifest and manifest[0]["role"] == "featured":
        header_lines.extend(["", f"![{manifest[0]['alt']}](imagenes/{manifest[0]['filename']})"])

    body_text = "\n\n".join(b for b in conv.blocks if b.strip())
    md_out = "\n".join(header_lines) + "\n\n" + body_text + "\n"

    (out_dir / "articulo.md").write_text(md_out, encoding="utf-8")
    (out_dir / "images_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "captions.json").write_text(
        json.dumps(conv.captions, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "quotes.json").write_text(
        json.dumps(conv.quotes, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"Title: {title}")
    print(f"Wrote: {out_dir / 'articulo.md'} ({len(md_out)} chars, {len(conv.blocks)} blocks)")
    print(f"Images: {len(manifest)} | Captions: {len(conv.captions)} | Quotes: {len(conv.quotes)}")


def cmd_prepare_png(args: argparse.Namespace) -> None:
    try:
        from PIL import Image
    except ImportError as exc:
        raise SystemExit("Pillow (PIL) is required for prepare-png: pip install pillow") from exc

    out_dir = Path(args.out_dir)
    src_dir = out_dir / "imagenes"
    dst_dir = out_dir / "imagenes_png"
    dst_dir.mkdir(parents=True, exist_ok=True)

    md_path = out_dir / "articulo.md"
    md_text = md_path.read_text(encoding="utf-8")

    converted = 0
    copied = 0
    for img_file in sorted(src_dir.iterdir()):
        ext = img_file.suffix.lower()
        if not img_file.is_file() or ext not in ALLOWED_EXTS:
            continue
        if ext == ".svg":
            print(f"WARN: Skipping SVG {img_file.name} (Google Docs rejects SVG; convert to PNG manually).")
            continue
        if ext in NATIVE_DOCS_EXTS:
            out_native = dst_dir / img_file.name
            shutil.copy2(img_file, out_native)
            copied += 1
            md_text = md_text.replace(f"(imagenes/{img_file.name})", f"(imagenes_png/{out_native.name})")
            print(f"Native kept: {out_native.name} ({out_native.stat().st_size} bytes)")
        else:
            out_png = dst_dir / f"{img_file.stem}.png"
            with Image.open(img_file) as im:
                im.save(out_png, "PNG")
            converted += 1
            md_text = md_text.replace(f"(imagenes/{img_file.name})", f"(imagenes_png/{out_png.name})")
            print(f"PNG ready: {out_png.name} ({out_png.stat().st_size} bytes)")

    if re.search(r"\(imagenes/[^)]+\.(?:webp|avif)\)", md_text, re.I):
        raise SystemExit("ERROR: Unconverted .webp/.avif reference remains in para_gdocs.md")

    # Strip inline/display math warnings check (non-fatal)
    if re.search(r"(?<!\\)\$[^\s$][^$]*\$", md_text):
        print("WARN: Possible LaTeX math '$' delimiters detected; review before gdocs import-md.")

    out_md = out_dir / "para_gdocs.md"
    out_md.write_text(md_text, encoding="utf-8")
    print(f"Prepared {converted} converted + {copied} native images -> {out_md}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert WordPress REST JSON to Google Docs Markdown.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_parse = sub.add_parser("parse", help="Parse wp_post.json into articulo.md + manifests")
    p_parse.add_argument("--input", required=True, help="Path to wp_post.json")
    p_parse.add_argument("--out-dir", required=True, help="Output scratch directory")
    p_parse.add_argument("--default-author", default="", help="Fallback author name if WP hides it")
    p_parse.add_argument("--site-label", default="", help="Display label for the source blog link")
    p_parse.add_argument(
        "--lang",
        choices=("en", "es"),
        default="en",
        help="Language for metadata header labels and featured image filename (default: en)",
    )
    p_parse.set_defaults(func=cmd_parse)

    p_png = sub.add_parser("prepare-png", help="Convert imagenes/* to PNG and write para_gdocs.md")
    p_png.add_argument("--out-dir", required=True, help="Scratch directory containing articulo.md & imagenes/")
    p_png.set_defaults(func=cmd_prepare_png)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
