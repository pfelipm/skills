#!/usr/bin/env python3
"""Generate an atomic gdocs batch JSON to style image captions and highlighted quotes.

Matches paragraphs in `gdocs readonly dump-body DOC_ID` output against `captions.json`
and optional `quotes.json` produced by `wp_to_gdocs_md.py parse`.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


MONO_HINTS = ("mono", "courier", "consolas", "menlo", "source code", "fira code", "jetbrains")


def normalize(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def is_code_run(text_style: dict) -> bool:
    font = (text_style.get("weightedFontFamily") or {}).get("fontFamily", "").lower()
    if any(h in font for h in MONO_HINTS):
        return True
    fg = ((text_style.get("foregroundColor") or {}).get("color") or {}).get("rgbColor")
    if fg:
        # Preserve non-black accent colors (commonly applied to inline code spans by import-md)
        r = float(fg.get("red", 0.0))
        g = float(fg.get("green", 0.0))
        b = float(fg.get("blue", 0.0))
        if max(abs(r - g), abs(g - b), abs(r - b)) > 0.05:
            return True
    return False


def hex_to_rgb(h: str) -> dict[str, float]:
    h = h.lstrip("#")
    return {
        "red": round(int(h[0:2], 16) / 255.0, 6),
        "green": round(int(h[2:4], 16) / 255.0, 6),
        "blue": round(int(h[4:6], 16) / 255.0, 6),
    }


def paragraph_text(el: dict) -> str:
    elems = el.get("paragraph", {}).get("elements", [])
    return "".join(e.get("textRun", {}).get("content", "") for e in elems)


def build_batch(
    body_json: dict,
    captions: list[str],
    quotes: list[str],
    caption_color_hex: str = "#5f6368",
    caption_size_pt: float = 9.5,
    quote_bg_hex: str = "#f1f5f9",
) -> tuple[list[dict], int, int, list[str], list[str]]:
    content = body_json.get("content") or body_json.get("body", {}).get("content") or []
    cap_rgb = hex_to_rgb(caption_color_hex)
    quote_rgb = hex_to_rgb(quote_bg_hex)

    ops: list[dict] = []
    matched_caps: set[int] = set()
    matched_quotes: set[int] = set()

    norm_caps = [normalize(c) for c in captions if normalize(c)]
    norm_quotes = [normalize(q) for q in quotes if normalize(q)]

    for el in content:
        p = el.get("paragraph")
        if not p:
            continue
        txt_norm = normalize(paragraph_text(el))
        if not txt_norm:
            continue
        p_start = el.get("startIndex")
        p_end = el.get("endIndex")
        if p_start is None or p_end is None:
            continue

        # 1. Check image captions
        cap_idx = next((i for i, c in enumerate(norm_caps) if i not in matched_caps and txt_norm == c), None)
        if cap_idx is not None:
            matched_caps.add(cap_idx)
            ops.append(
                {
                    "op": "raw",
                    "raw_request": {
                        "updateParagraphStyle": {
                            "range": {"startIndex": p_start, "endIndex": p_end},
                            "paragraphStyle": {
                                "alignment": "CENTER",
                                "spaceAbove": {"magnitude": 4, "unit": "PT"},
                                "spaceBelow": {"magnitude": 14, "unit": "PT"},
                            },
                            "fields": "alignment,spaceAbove,spaceBelow",
                        }
                    },
                }
            )
            for run in p.get("elements", []):
                tr = run.get("textRun")
                if not tr:
                    continue
                r_start = run.get("startIndex")
                r_end = run.get("endIndex")
                raw_content = tr.get("content", "")
                if r_start is None or r_end is None:
                    continue
                # Exclude trailing newline so paragraph terminator stays untouched
                if raw_content.endswith("\n"):
                    r_end -= 1
                if r_end <= r_start:
                    continue
                ts = tr.get("textStyle", {})
                if is_code_run(ts):
                    ops.append(
                        {
                            "op": "raw",
                            "raw_request": {
                                "updateTextStyle": {
                                    "range": {"startIndex": r_start, "endIndex": r_end},
                                    "textStyle": {
                                        "italic": True,
                                        "fontSize": {"magnitude": caption_size_pt, "unit": "PT"},
                                    },
                                    "fields": "italic,fontSize",
                                }
                            },
                        }
                    )
                else:
                    ops.append(
                        {
                            "op": "raw",
                            "raw_request": {
                                "updateTextStyle": {
                                    "range": {"startIndex": r_start, "endIndex": r_end},
                                    "textStyle": {
                                        "italic": True,
                                        "fontSize": {"magnitude": caption_size_pt, "unit": "PT"},
                                        "foregroundColor": {"color": {"rgbColor": cap_rgb}},
                                    },
                                    "fields": "italic,fontSize,foregroundColor",
                                }
                            },
                        }
                    )
            continue

        # 2. Check blockquotes (also accept literal leading "> " in case Docs keeps it)
        txt_no_gt = re.sub(r"^>\s*", "", txt_norm)
        q_idx = next(
            (i for i, q in enumerate(norm_quotes) if i not in matched_quotes and (txt_norm == q or txt_no_gt == q)),
            None,
        )
        if q_idx is not None:
            matched_quotes.add(q_idx)
            for run in p.get("elements", []):
                tr = run.get("textRun")
                if not tr:
                    continue
                r_start = run.get("startIndex")
                r_end = run.get("endIndex")
                raw_content = tr.get("content", "")
                if r_start is None or r_end is None:
                    continue
                if raw_content.endswith("\n"):
                    r_end -= 1
                if r_end <= r_start:
                    continue
                # Highlight text runs; keep already-italic runs italic (do not force italic on standalone emoji prefixes)
                ts = tr.get("textStyle", {})
                style_obj: dict = {"backgroundColor": {"color": {"rgbColor": quote_rgb}}}
                fields = ["backgroundColor"]
                if ts.get("italic"):
                    style_obj["italic"] = True
                    fields.append("italic")
                ops.append(
                    {
                        "op": "raw",
                        "raw_request": {
                            "updateTextStyle": {
                                "range": {"startIndex": r_start, "endIndex": r_end},
                                "textStyle": style_obj,
                                "fields": ",".join(fields),
                            }
                        },
                    }
                )

    unmatched_caps = [norm_caps[i] for i in range(len(norm_caps)) if i not in matched_caps]
    unmatched_quotes = [norm_quotes[i] for i in range(len(norm_quotes)) if i not in matched_quotes]
    return ops, len(matched_caps), len(matched_quotes), unmatched_caps, unmatched_quotes


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Google Docs batch JSON for caption and quote styling.")
    parser.add_argument("--body", required=True, help="Path to JSON output from `gdocs readonly dump-body`")
    parser.add_argument("--captions", required=True, help="Path to captions.json")
    parser.add_argument("--quotes", default="", help="Optional path to quotes.json")
    parser.add_argument("--out", required=True, help="Output path for batch JSON")
    parser.add_argument("--caption-color", default="#5f6368", help="Hex color for captions (default: #5f6368)")
    parser.add_argument("--caption-size", type=float, default=9.5, help="Font size in pt for captions (default: 9.5)")
    parser.add_argument("--quote-bg", default="#f1f5f9", help="Hex highlight color for quotes (default: #f1f5f9)")
    args = parser.parse_args()

    body = json.loads(Path(args.body).read_text(encoding="utf-8"))
    captions = json.loads(Path(args.captions).read_text(encoding="utf-8"))
    quotes = json.loads(Path(args.quotes).read_text(encoding="utf-8")) if args.quotes else []

    ops, n_caps, n_quotes, miss_caps, miss_quotes = build_batch(
        body,
        captions,
        quotes,
        caption_color_hex=args.caption_color,
        caption_size_pt=args.caption_size,
        quote_bg_hex=args.quote_bg,
    )

    Path(args.out).write_text(json.dumps(ops, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Generated {len(ops)} batch ops -> {args.out}")
    print(f"Matched captions: {n_caps}/{len(captions)} | Matched quotes: {n_quotes}/{len(quotes)}")
    if miss_caps:
        print(f"WARN: Unmatched captions ({len(miss_caps)}):", file=sys.stderr)
        for m in miss_caps:
            print(f"  - {m[:100]}", file=sys.stderr)
    if miss_quotes:
        print(f"WARN: Unmatched quotes ({len(miss_quotes)}):", file=sys.stderr)
        for m in miss_quotes:
            print(f"  - {m[:100]}", file=sys.stderr)


if __name__ == "__main__":
    main()
