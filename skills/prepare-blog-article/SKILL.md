---
name: prepare-blog-article
description: >-
  Prepare a new blog article end-to-end from research/context to a publication-ready pageless
  Google Doc in Drive (`images/` or `imágenes/` backup subfolder), complete with a 16:9
  dark-editorial cover illustration, SVG/PNG/WebP diagrams, browser-captured composite
  screenshots, uniform editorial caption styling, and optional tracking in a Notion projects
  database. Use whenever the user asks to draft, outline, illustrate, or prepare a new blog post
  or follow-up article before publishing (for archiving an already-published post, use
  `archive-web-article`).
---

# Prepare Blog Article (`prepare-blog-article`)

End-to-end pre-publication workflow for technical and educational blog articles, producing a clean
native **pageless Google Doc** in Google Drive plus ready-to-upload visual assets (`.png`/`.webp`
and editable `.svg`), with optional tracking in a Notion projects database so the same page can
later be handed off cleanly to `archive-web-article` once the post is published.

## Prerequisites

- **Google Workspace CLIs:** `gdrive` and `gdocs` plugins signed in.
- **Local tools:** Python 3 with **Pillow** (`PIL`) for WebP conversion, and **`rsvg-convert`** (librsvg) for SVG → PNG rendering.
- **Optional:**
  - **Image generation** (e.g., `image-generator` subagent or equivalent) for the 16:9 text-free editorial cover illustration (Step 3).
  - **Browser automation** (e.g., `browser` subagent, Playwright, or Chrome DevTools MCP) for real web screenshots and comparisons (Step 3).
  - **`curl`** if fetching a previously published post in a multi-part series (Step 1).
  - **Notion MCP server** (only needed for Step 5).

## Inputs & Local Workspace Anchors

1. **Optional machine-local defaults:** check whether `./local-anchors.md` exists alongside this `SKILL.md` (never commit personal IDs to a public repository). If present, load default Drive folder IDs, voice/style guide references, language conventions, and Notion database schema/conventions from it.
2. **Collect only what is missing:**
   - Target Google Drive parent folder (URL, folder ID, or name).
   - Source context, notes, or prior article URL(s) (especially for multi-part series).
   - Author voice/style guide document (optional).
   - Notion projects database / data source URL or ID (optional — only when tracking is desired).
3. **Local scratch directory:** always use `<artifact-dir>/scratch/post_<short-slug>/` (never write draft Markdown, SVGs, or captures inside a code repository).

---

## Step 1 — Ground Voice, Sources & Outline Gate

1. Read all user-supplied sources/context plus any configured style/voice guide and previous part(s) (to preserve continuity and avoid repetition).
2. Inspect the target parent folder in Google Drive (`gdrive readonly ls`) to match existing naming conventions (e.g., `YYYY MM <Short Topic>`).
3. **Propose before drafting:** present a concise section outline and **2–3 title options** following the article language's capitalization rules (e.g., sentence case in Spanish per RAE).
   - If the user has not chosen a final title yet, proceed with `[Provisional title]` (or `[Título provisional]`) and keep all candidate titles in a top editorial note clearly marked for removal before publishing.

---

## Step 2 — Create Drive Folder & Pageless Google Doc Draft

1. Create the article folder and originals subfolder (`images` or `imágenes`, matching the article language or local convention):
   ```bash
   gdrive mutate mkdir "<YYYY> <MM> <Short Topic>" --parent <YEAR_FOLDER_ID>
   gdrive mutate mkdir "<images-or-imágenes>" --parent <ARTICLE_FOLDER_ID>
   ```
   *(Read the folder ID from plain-text stdout; do not pipe to `jq`.)*
2. Write the clean Markdown draft into `<scratch>/draft.md`:
   - Enforce consistent capitalization and voice across titles, headings, and tables.
   - Avoid Markdown `>` blockquotes when importing via `gdocs mutate import-md` (they degrade to plain text); use italic callout lines (`💡 *«...»*`) or style via `batch`.
   - For screenshots pending capture, insert clear placeholders: `[📸 PENDING CAPTURE N — <filename>.webp: ...]` (or localized equivalent such as `CAPTURA PENDIENTE N`).
3. Import directly as a native **pageless** Google Doc:
   ```bash
   gdocs mutate import-md "<scratch>/draft.md" \
     --title "<Title or working title — draft>" \
     --folder <ARTICLE_FOLDER_ID> \
     --pageless \
     --max-image-width 680
   ```
   If pending capture markers exist, highlight them with `gdocs mutate format-text <DOC_ID> --text "CAPTURA PENDIENTE N" --bold --background-color "#fef3c7"` (or match your chosen marker text).

---

## Step 3 — Visual Assets (Editorial System + Mandatory QA)

Number all assets sequentially in article reading order (`00-featured` / `00-destacada`, `01-...`, `02-...`).

1. **Cover (`00-...png` + `.webp`):** invoke an image-generation tool for a 16:9 panoramic editorial illustration (`#0b1120` → `#19183e`, subtle dot grid, glassmorphic isometric accents in cyan/blue/violet/emerald, **strictly zero text, letters, or numbers**).
2. **Vector Diagrams (`*.svg` + `.png` + `.webp`, `1920×1080`):**
   - Dark-slate palette (`#0b1120` → `#19183e`, 5 px top gradient bar, `#0f172a` rounded cards with colored top accents, clean sans-serif + monospace fonts installed on the host).
   - Use **pure SVG vector icons and arrows only** (avoid emojis or rare Unicode arrows like `⤵` inside `<text>`, which may render inconsistently in `rsvg-convert`).
   - Render via `rsvg-convert -w 1920 -h 1080 in.svg -o out.png`.
3. **Real Web Captures via `browser` Subagent (`Model: "flash"`):**
   - Group captures by **origin** (reuse the same browser subagent via `send_message` for multiple URLs on the same domain) so `BROWSER_HOST_FACTS` yields a verified screenshot path per turn without repeated access prompts.
   - If a site redirects to an authentication host (e.g., `accounts.google.com`), pause, ask the user to sign in directly in the browser pane, and resume the same tab via `send_message`.
   - Trim ~16 px browser scrollbars and **always use `preserveAspectRatio="xMidYMid meet"`** (never `slice`, which clips side text). Use stacked **top/bottom** layouts (`1600 px` wide) for before/after comparisons and a **1920×1080 triptych** for 3-way comparisons.
4. **Mandatory Visual QA:** inspect **every** final PNG with `read_file` before uploading. Fix any clipping, overlap, or misaligned text and re-render before continuing.
5. **WebP export & Drive upload:** export every PNG to `.webp` (`PIL` `quality=88, method=6`) and upload `.png` + `.webp` (plus `.svg` for diagrams) into the Drive originals subfolder. If Drive hits transient `403 RATE_LIMIT_EXCEEDED`, retry failed files individually.

---

## Step 4 — Embed Images & Apply Editorial Caption Styling

1. Update `<scratch>/draft.md` with local PNG paths (`![alt](/abs/path/to/image.png)` + italic caption line) and push via:
   ```bash
   gdocs mutate import-md "<scratch>/draft.md" \
     --update <DOC_ID> \
     --pageless \
     --max-image-width 680
   ```
2. Because `import-md --update` resets paragraph/text styling, **always re-apply editorial caption formatting** right after every update:
   ```bash
   gdocs readonly dump-body <DOC_ID> > "<scratch>/doc_body.json"
   python3 -B ~/.gemini/config/skills/prepare-blog-article/scripts/style_doc_captions.py \
     --body "<scratch>/doc_body.json" \
     --out "<scratch>/captions_batch.json"
   gdocs mutate batch <DOC_ID> -f "<scratch>/captions_batch.json"
   ```
   Applies uniform styling matching `archive-web-article`: `CENTER`, `4 pt` above / `14 pt` below, italic, `9.5 pt`, `#5f6368`.
3. Verify with `gdocs readonly list-images <DOC_ID>` (exact count), `gdocs readonly word-count <DOC_ID>`, and confirm zero leftover pending-capture markers.

---

## Step 5 — Optional Notion Project Tracking

Only when the user requests tracking or configures a Notion database in `./local-anchors.md`:

1. Read `notion://docs/notion-flavored-markdown-spec` and call `notion-fetch` on the target database/data source (plus a recent sibling page if helpful) to inspect its **actual** properties, status options, icon, and page structure. Never assume fixed property names unless supplied by `./local-anchors.md`.
2. Create the project page with `notion-create-pages` (`allow_async: false`) using the database's active/in-progress status option, linking the Drive article folder in the materials URL property (if present) and using native `<mention url="...">` tags for related Notion pages.
3. Structure the page body into clear toggle/section blocks (matching any existing template in `./local-anchors.md` or the sibling page):
   - **Content / Outline:** `<callout icon="📌" color="blue_bg">` **TL;DR**, candidate title options (if undecided), and a bullet outline linked to the Google Doc.
   - **Materials / Assets:** Drive folder + originals subfolder links, pageless Google Doc link, visual asset inventory (dimensions, formats, WebP sizes), public URLs referenced, and `<mention>` links to related Notion projects.
   - **Closing / Next Steps:** `- [ ]` pre-publish checklist (choose final title & rename Doc/Notion, review length & strip editorial note, upload WebPs to the CMS, publish + update evidence/status, prepare social posts).
4. Verify the created page with `notion-fetch` (confirm properties, resolved mentions, toggles, and zero stray literal HTML tags) and return clickable links to Notion, Google Docs, and Drive.

---

## Handoff After Publication

Once the article is published on the blog, run **`archive-web-article`** pointing to the published URL, the same Drive folder, and the same Notion project page so the published version replaces the draft cleanly and transitions the project to its completed status.
