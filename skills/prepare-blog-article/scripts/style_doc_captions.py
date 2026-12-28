#!/usr/bin/env python3
"""Generate a Google Docs batch JSON payload to apply editorial styling to image captions.

Matches every non-empty paragraph immediately following an inline image paragraph
(within the next 2 elements) and applies:
- Paragraph: CENTER alignment, 4 pt spaceAbove, 14 pt spaceBelow
- Text: italic, 9.5 pt, slate gray #5f6368
"""

import argparse
import json
import sys


CAPTION_COLOR = {
    "red": 0.37254903,
    "green": 0.3882353,
    "blue": 0.40784314,
}


def build_caption_ops(doc_json: dict) -> tuple[list[dict], list[str]]:
    body = doc_json.get("body", doc_json)
    content = body.get("content", []) if isinstance(body, dict) else body
    ops: list[dict] = []
    matched_texts: list[str] = []

    for i, el in enumerate(content):
        paragraph = el.get("paragraph")
        if not paragraph:
            continue
        if not any("inlineObjectElement" in elem for elem in paragraph.get("elements", [])):
            continue

        for j in range(i + 1, min(i + 3, len(content))):
            caption_p = content[j].get("paragraph")
            if not caption_p:
                continue
            text = "".join(
                elem.get("textRun", {}).get("content", "")
                for elem in caption_p.get("elements", [])
            ).strip()
            if not text:
                continue

            start = content[j]["startIndex"]
            end = content[j]["endIndex"]
            matched_texts.append(f"[{start}:{end}] {text[:80]}")

            ops.append(
                {
                    "op": "raw",
                    "raw_request": {
                        "updateParagraphStyle": {
                            "range": {"startIndex": start, "endIndex": end},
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
            ops.append(
                {
                    "op": "raw",
                    "raw_request": {
                        "updateTextStyle": {
                            "range": {"startIndex": start, "endIndex": end - 1},
                            "textStyle": {
                                "italic": True,
                                "fontSize": {"magnitude": 9.5, "unit": "PT"},
                                "foregroundColor": {"color": {"rgbColor": CAPTION_COLOR}},
                            },
                            "fields": "italic,fontSize,foregroundColor",
                        }
                    },
                }
            )
            break

    return ops, matched_texts


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build gdocs mutate batch JSON to style image captions."
    )
    parser.add_argument("--body", required=True, help="Path to gdocs readonly dump-body JSON.")
    parser.add_argument("--out", required=True, help="Output path for batch JSON.")
    args = parser.parse_args()

    with open(args.body, encoding="utf-8") as f:
        doc_json = json.load(f)

    ops, matched = build_caption_ops(doc_json)
    if not ops:
        print("ERROR: No image captions found in document body.", file=sys.stderr)
        return 1

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(ops, f, indent=2, ensure_ascii=False)

    for idx, line in enumerate(matched, 1):
        print(f"Caption {idx}: {line}")
    print(f"Generated {len(ops)} batch operations for {len(matched)} captions -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
