---
name: archive-web-article
description: >-
  Archive a published web article (WordPress or general blog post) faithfully into Google Drive
  as a native pageless Google Doc with embedded full-resolution images and an original-images
  backup subfolder (`images/` or `imágenes/`), apply editorial styling to image captions and
  quotes, verify visually via PDF export, and optionally sync a TL;DR, outline, and Drive links
  into a Notion project page. Use whenever the user asks to archive, save, mirror, or back up a
  published blog post or web article into Drive/Docs and/or Notion.
---

# Archive Web Article (`archive-web-article`)

Archive the **published** version of a web article (source of truth, never an older local draft) into Google Drive as a clean, native **pageless Google Doc** with embedded images, preserve the original image files inside a backup subfolder (`images/` for English or `imágenes/` for Spanish, matching the article language or user convention), and optionally update the corresponding Notion page.

## Prerequisites

- **Google Workspace CLIs:** `gdrive` and `gdocs` plugins signed in.
- **Local tools:** Python 3 with **Pillow** (`PIL`) for WebP/AVIF → PNG conversion, `curl`, `file`, and **`pdftoppm`** (Poppler) for single-export visual QA.
- **Optional:** Notion MCP server (only needed for Step 6).

## Inputs & Workspace Hygiene

Collect only what is missing:
- **Published article URL** (required).
- **Target Google Drive folder** (URL, folder ID, or name) (required).
- **Notion project page URL/ID** (optional — update only when provided or requested).

Use a scratch directory inside the conversation artifact folder (never inside the user's git repository):

```bash
SCRATCH="<artifact-dir>/scratch/archive_<short-slug>"
mkdir -p "$SCRATCH/imagenes"
```

---

## Step 1 — Fetch the Published Source

### Preferred path (WordPress REST API)
Extract the slug from the URL and fetch the canonical JSON with `_embed` (clean HTML, exact dates, categories, tags, and featured media without menus/cookie banners):

```bash
curl -fsSL "https://<domain>/wp-json/wp/v2/posts?slug=<slug>&_embed" -o "$SCRATCH/wp_post.json"
```

- Run sandboxed first. If blocked by the sandbox network boundary (e.g., HTTP 403), retry **only** that single `curl` command with `BypassSandbox: true`.
- Verify the JSON array is non-empty (`len == 1`).

### Fallback path (non-WordPress or disabled REST API)
Fetch the page HTML and extract main content using `defuddle parse <url> --md` (see the `defuddle` skill if installed) or an HTML parser targeting `<article>` / `.entry-content`. Stop and report if the site is gated behind a CAPTCHA or anti-bot wall.

---

## Step 2 — Parse, Download Original Images & Prepare Docs Media

1. Run [wp_to_gdocs_md.py](./scripts/wp_to_gdocs_md.py) in `parse` mode using `python3 -B` (avoids writing `__pycache__` into a read-only skills directory). Pass `--lang en` or `--lang es` to match the article language, and **always pass `--default-author`** when the author is known (hardened WordPress sites disable `/wp/v2/users` and return `rest_no_route` 404 in `_embedded.author`):

   ```bash
   python3 -B ~/.gemini/config/skills/archive-web-article/scripts/wp_to_gdocs_md.py parse \
     --input "$SCRATCH/wp_post.json" \
     --out-dir "$SCRATCH" \
     --lang es \
     --default-author "<Author Name>" \
     --site-label "<blog label>"
   ```

   This writes:
   - `articulo.md` (standard Markdown metadata header — **no YAML frontmatter** — plus clean body and image references).
   - `images_manifest.json` (ordered list with `candidate_url` stripped of `-WxH` resize suffixes and `fallback_url`).
   - `captions.json` (figure and table captions) and `quotes.json` (one entry per blockquote paragraph), used in Step 4 for styling.

2. Skim `$SCRATCH/articulo.md` with `read_file` to verify there are no leftover HTML tags, broken bold markers, or missing sections. Preserve the author's exact published wording verbatim.

3. Download every image from `images_manifest.json` into `$SCRATCH/imagenes/<filename>`:
   - Try `candidate_url` first (full-resolution original), falling back to `fallback_url` if the un-suffixed URL returns 404.
   - Verify with `file "$SCRATCH/imagenes/"*` and `ls -lh` that every file is a valid non-empty image (never an HTML 404 page).

4. Prepare Docs-compatible images in `$SCRATCH/imagenes_png/` and rewrite references into `$SCRATCH/para_gdocs.md`:

   ```bash
   python3 -B ~/.gemini/config/skills/archive-web-article/scripts/wp_to_gdocs_md.py prepare-png \
     --out-dir "$SCRATCH"
   ```

   - Formats already supported natively by Google Docs (`.png`, `.jpg`, `.jpeg`, and animated **`.gif`**) are **copied untouched** so GIF animations are preserved.
   - Non-native formats (`.webp`, `.avif`) are converted to lossless `.png`.
   - `.svg` files emit a warning and are skipped (convert them to PNG manually first).

---

## Step 3 — Archive in Google Drive (`gdrive` + `gdocs`)

Read the `gdrive` and `gdocs` skills if you have not yet checked their permission rules.

1. Confirm the target folder ID (`gdrive readonly search --name-contains "..." --json` if only a name was given) and check its contents (`gdrive readonly ls <FOLDER_ID> --json`).
2. Create the originals subfolder inside `<FOLDER_ID>` (`images` for English articles, `imágenes` for Spanish articles, or reuse an existing subfolder if present):

   ```bash
   gdrive mutate mkdir "<images-or-imágenes>" --parent <FOLDER_ID>
   ```

   > **Output format note:** `gdrive mutate mkdir` and `gdocs mutate import-md` emit plain-text lines (`Created folder: ... (ID: ...)` / `Created: ... (ID: ...)` + `Link: ...`) even when `--json` is passed. Read the ID directly from text instead of piping stdout into `jq` or `json.loads`.

   Upload all original files from `$SCRATCH/imagenes/` into the returned `<IMAGES_FOLDER_ID>`:

   ```bash
   gdrive mutate upload "$SCRATCH/imagenes/<file>" --parent <IMAGES_FOLDER_ID>
   ```

   > If a batch of parallel uploads hits a transient `RATE_LIMIT_EXCEEDED` (403) error on Drive API, retry the failed upload(s) individually.

3. Import `$SCRATCH/para_gdocs.md` directly as a **native pageless Google Doc** (do **not** upload a `.md` file unless the user explicitly asks for one):

   ```bash
   gdocs mutate import-md "$SCRATCH/para_gdocs.md" \
     --title "<exact article title>" \
     --folder <FOLDER_ID> \
     --pageless \
     --polish-layout \
     --auto-fit-tables \
     --max-image-width 650
   ```

   Capture the created `<DOC_ID>` and `Link:` URL. Note that if the article contains tall vertical mobile screenshots inside `wp-block-columns`, see **Known Pitfalls** below.

---

## Step 4 — Apply Editorial Styling (Captions & Quotes)

1. Dump the created document body JSON:

   ```bash
   gdocs readonly dump-body <DOC_ID> > "$SCRATCH/doc_body.json"
   ```

2. Generate the atomic batch styling payload with [build_caption_batch.py](./scripts/build_caption_batch.py):

   ```bash
   python3 -B ~/.gemini/config/skills/archive-web-article/scripts/build_caption_batch.py \
     --body "$SCRATCH/doc_body.json" \
     --captions "$SCRATCH/captions.json" \
     --quotes "$SCRATCH/quotes.json" \
     --out "$SCRATCH/captions_batch.json"
   ```

   - **Image & table captions:** centered (`CENTER`), italic, `9.5 pt`, slate gray `#5f6368`, spacing `4 pt` above / `14 pt` below. Preserves bold lead-ins, inline code font/color, and hyperlink accent colors automatically.
   - **Blockquotes:** soft slate highlight `#f1f5f9` without forcing italic onto standalone emoji prefixes (accepts both stripped quotes and literal leading `> `).

3. Apply in a single batch API call:

   ```bash
   gdocs mutate batch <DOC_ID> -f "$SCRATCH/captions_batch.json"
   ```

---

## Step 5 — Visual QA (Quota-Friendly)

1. Verify every image is embedded:

   ```bash
   gdocs readonly list-images <DOC_ID>
   ```

   Confirm the row count matches `len(images_manifest.json)`. If any image is missing, insert it explicitly with `gdocs mutate insert-image-from-file <DOC_ID> "$SCRATCH/imagenes_png/<file>" --after "<anchor text>"`.

2. Export **a single PDF** and render locally with `pdftoppm` (avoid repeated per-page `--format png` exports, which trigger Drive RPM quota errors):

   ```bash
   gdocs readonly export <DOC_ID> --format pdf -o "$SCRATCH/preview.pdf"
   pdftoppm -png -r 120 "$SCRATCH/preview.pdf" "$SCRATCH/page"
   ```

3. Visually inspect **every** rendered page `$SCRATCH/page-*.png` using `read_file`: verify clean header metadata, sharp embedded images, centered styled captions, highlighted quotes, tables, code blocks, and intact formatting.

---

## Step 6 — Optional Notion Sync

Only when the user provides or requests updating a Notion project page:

1. Read `notion://docs/notion-flavored-markdown-spec` and fetch the target Notion page (`notion-fetch`) first to inspect its **actual** properties, headings, and toggles — never assume fixed property or section names.
2. If the database schema includes a materials/Drive folder URL property (for example, `Materials URL` or `URL materiales`), update it to `https://drive.google.com/drive/folders/<FOLDER_ID>` using `notion-update-page` (`command: "update_properties"`).
3. Update the existing body sections via `command: "update_content"` (keeping unrelated toggles/sections and the page icon intact):
   - **Content / outline toggle or section** (e.g., an existing outline/script toggle, or at the top of the body if the page is empty): add a `<callout icon="📌" color="blue_bg">` **TL;DR** + bulleted outline reflecting the **actual published article** + link to the native pageless Google Doc.
   - **Resources / materials toggle or section** (if present): list links to the Drive archive folder (noting the native pageless Doc and the `images/` or `imágenes/` originals subfolder), the Google Doc itself, the published blog URL, and preserve any prior unrelated project links (such as a GitHub repo or previous Drive folder).
4. If `notion-update-page` reports `warnings`, re-fetch the page once to verify the final rendered state.

---

## Known Pitfalls

- **WebP / AVIF / SVG vs. animated GIF in Google Docs API:** Direct Docs image embedding rejects SVG and can fail/skip WebP or AVIF, while **animated `.gif` files are supported natively**. `prepare-png` copies `.png`/`.jpg`/`.jpeg`/`.gif` untouched (preserving animation frames) and converts only `.webp`/`.avif` to PNG while keeping original downloads intact inside Drive's backup subfolder.
- **Hardened WordPress `_embedded.author` 404:** Sites that disable `/wp/v2/users` return `{'code': 'rest_no_route', 'data': {'status': 404}}` inside `_embedded.author`. Always pass `--default-author` when the author is known.
- **Non-JSON stdout on `mkdir` / `import-md`:** Even with `--json`, `gdrive mutate mkdir` and `gdocs mutate import-md` print plain-text status lines (`ID: ...`, `Link: ...`). Do not pipe them into `jq` or `json.loads`.
- **Tall portrait screenshots inside `wp-block-columns`:** Gutenberg column layouts flatten vertically in Markdown; with `--max-image-width 650`, tall mobile screenshots (e.g. `484×1080`) render around `363×810 pt`, which reads fine in pageless mode but can push captions onto the next page in paginated PDF exports. Lower `--max-image-width` or place pairs into a 2-column table if PDF pagination matters.
- **YAML frontmatter in Google Docs `.md` viewer:** Docs does not parse YAML frontmatter; a closing `---` right beneath metadata lines turns the whole block into a giant Setext H2 heading. Always use a standard Markdown metadata bullet list followed by a blank line and `---`.
- **WordPress lazy-loading & lightbox icons:** Always ignore `button`/`svg` children inside `<figure>` and check `data-orig-file`, `data-lazy-src`, `data-src`, and highest-width `srcset` before `src`.
- **Drive API per-minute quota:** Exporting individual pages as PNG repeatedly hits `RATE_LIMIT_EXCEEDED`; export one PDF and rasterize locally with `pdftoppm`.
- **Plugin permissions:** First `gdrive mutate` / `gdocs mutate` call may ask for `gdrive.write`, `gdrive.delete`, or `gdocs.write` via `ask_custom_permission`. Follow the respective skill instructions.
