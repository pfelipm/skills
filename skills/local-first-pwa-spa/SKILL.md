---
name: local-first-pwa-spa
description: >-
  Build, harden, verify, and publish local-first, 100% client-side Single-File SPAs and PWAs
  (GitHub Pages or custom domain) with CVE-checked ESM dependencies, strict CORS+SRI verification,
  statically compiled Tailwind CSS, atomic offline Service Workers with dual-layer update UX,
  binary magic-byte file sniffing, and automated pre-release verification. Use whenever creating,
  auditing, refactoring, hardening, testing, or shipping a static client-side SPA/PWA web tool.
---

# Local-First Client-Side SPA & PWA (`local-first-pwa-spa`)

Apply these security, offline-PWA, file-handling, verification, and release standards whenever creating, auditing, upgrading, or publishing a static client-side SPA/PWA (such as PDF/image utilities hosted on GitHub Pages).

## Prerequisites

- **Node.js (v18+ with ESM support):** required to run the zero-dependency static auditor (`scripts/audit_spa.mjs`, including `node --check`) and `npx tailwindcss@...` for static CSS compilation.
- **Local CLI tools:** **`curl`** and **`openssl`** (for fetching pinned CDN bundles and computing verified `sha384` SRI hashes) and **Python 3** (or any local static HTTP server such as `python3 -m http.server`) for pre-release verification.
- **Optional:** browser automation (e.g., `browser` subagent, `browse` MCP, Chrome DevTools MCP, or Playwright) for live end-to-end verification and Service Worker / PWA checks.

## 1. Supply-Chain Security & Dependency Hygiene

1. **No Legacy UMD Versions by Inertia (Check CVEs First)**:
   - Before adding or keeping any client-side parser (PDF, ZIP, images, Office, Markdown), verify the latest stable release and check for known CVEs.
   - Do **not** pick an outdated UMD build (e.g., `pdf.js 3.11.174`, vulnerable to `CVE-2024-4367`) just to use a classic `<script>` tag. Prefer current ES Modules (`<script type="module">` + `<link rel="modulepreload">` + an explicit readiness promise such as `window.__libReady`).
   - Apply defense in depth on parsers: disable dynamic code evaluation whenever supported (e.g., centralize all `pdfjsLib.getDocument()` calls through a single helper passing `{ data, isEvalSupported: false }`).

2. **100 % Pinned CDN Dependencies with CORS + Verified SRI**:
   - Pin exact semantic versions on every external `<script>` / `<link>` URL (never floating `@latest` or unversioned endpoints).
   - Require `crossorigin="anonymous"` and a real `integrity="sha384-..."` attribute computed directly from the fetched CDN bytes (`curl -sS <url> | openssl dgst -sha384 -binary | openssl base64 -A`). Never guess or copy unverified hashes.

3. **Compile Tailwind CSS Statically for Production (No Play CDN)**:
   - Treat `cdn.tailwindcss.com` strictly as a rapid-prototyping tool—never ship it to production (it executes unverified third-party JS without SRI, triggers console warnings, delays first paint, and forces `no-cors` opaque SW caching).
   - Before release, compile only the used utility classes statically (e.g., `npx tailwindcss@3.4.17 -i input.css -o out.css --content index.html --minify` with `darkMode: 'class'`) and embed the minified output in `<style id="tailwind-compiled">` (or a local precached `styles.css`).
   - **Maintenance rule:** whenever a future edit introduces a brand-new Tailwind utility class not previously present in the HTML, re-run the static Tailwind build step so the new class is compiled into `<style id="tailwind-compiled">`.

4. **Localize Branding & Profile Images (Zero Third-Party Image Hotlinks)**:
   - Never hotlink avatars, logos, or static UI images from third-party hosts (e.g., Google Drive `/thumbnail?id=...`, Gravatar, or external CDNs)—they emit unrequested network calls on every install/update, break when upstream URLs change, and introduce opaque cache entries.
   - **Repo file vs. inline Base64:**
     - For GitHub Pages PWAs that already serve `./icons/`, store an optimized local WebP (e.g., `./icons/avatar.webp`, 2× Retina dimensions) and precache it in `APP_SHELL` of `sw.js` (~33 % smaller than Base64, keeps HTML clean, easy to replace, 100 % offline from install).
     - Reserve inline Base64 WebP data URIs strictly for standalone single-file HTML distributions meant to run without companion asset folders (e.g., `file://` or `HtmlService`).

---

## 2. Atomic Service Worker & Dual-Layer PWA Update UX

1. **Atomic, 100 % CORS-Verifiable `sw.js`**:
   - Bump `CACHE_VERSION` (`<app>-vX.Y.Z`) on every release.
   - In `install`:
     - Precache local `APP_SHELL` (`./`, `./index.html`, `./manifest.json`, icons) with `{ cache: 'reload' }` so updates bypass HTTP cache.
     - Precache every external CDN script, ESM module, and worker with `{ mode: 'cors', credentials: 'omit' }` so SRI verification succeeds 100 % offline. Avoid `no-cors` / opaque cache lists.
     - Throw if any `res.ok` is false so a flaky network aborts `install` cleanly without touching the active cache.
   - In `activate`: delete every cache key `!== CACHE_VERSION` and call `self.clients.claim()`.
   - In `message`: call `self.skipWaiting()` only on an explicit `{ type: 'SKIP_WAITING' }` command from the UI.
   - In `fetch`: serve `navigate` requests cache-first from `./index.html`; serve subresources cache-first using `await cache.match(request.url) || await cache.match(request)` (matching by URL ensures cross-origin ESM modules and blob-wrapped module workers—such as PDF.js `4.x` `pdf.worker.min.mjs`—resolve cleanly offline).

2. **Frictionless Update Detection & Persistent UI Signal**:
   - Register `./sw.js` with `{ updateViaCache: 'none' }` and check for updates on load, `online`, and `visibilitychange` (throttled to ~60 s).
   - Guard `controllerchange` with `hadControllerAtLoad` so first-time SW installation does not cause a spurious reload.
   - Implement a **dual-layer update indicator** (non-blocking, persistent until accepted):
     1. **Transient toast** (`#pwa-toast-region` + `aria-live` announcer) suppressed while the About `<dialog>` is open (`pendingSwToast` flushed on `close`) so it never renders behind top-layer modals.
     2. **Persistent indicators**: an emerald dot on the Info `(i)` button + an emerald **«Actualizar versión»** pill inside `<dialog id="about-modal" closedby="any">` next to the version badge (`vX.Y.Z · DD/MM/YYYY`), marking itself busy (`aria-disabled="true"`) while posting `{ type: 'SKIP_WAITING' }`.

3. **Chromium-Safe PWA Manifest Icons & Local Favicon**:
   - In `manifest.json`, always declare raster PNG icons **first** (`192x192` and `512x512`, covering both `any` and `maskable`—prefer dedicated `192x192` and `512x512` maskable PNGs) and place any SVG entry (`"sizes": "any"`) **last** in `icons[]`, precaching every icon in `APP_SHELL` of `sw.js`.
   - **Why:** listing an SVG with `"sizes": "any"` (`square_size_px: 0`) before the PNG entries can cause Chromium's desktop *Open in app* omnibox chip (`IntentChipButton`) to render an empty background circle even when `chrome://apps` and `chrome://app-icon/<id>/16` display properly.
   - Link `./manifest.json` and a real local favicon (`<link rel="icon" type="image/svg+xml" href="./icons/icon.svg">` plus `<link rel="icon" type="image/png" sizes="192x192" href="./icons/icon-192.png">`) instead of an inline `data:image/svg+xml,...` favicon.

---

## 3. Defensive Client-Side File Handling

1. **Sniff Real Binary Magic Bytes (Never Trust Extension or `file.type`)**:
   - Before passing user files to strict binary encoders/decoders (e.g., `pdf-lib`'s `embedPng`/`embedJpg`), inspect leading magic bytes (`89 50 4E 47 0D 0A 1A 0A` for PNG, `FF D8 FF` for JPEG, `25 50 44 46 2D` for `%PDF-`).
   - When an image has a misleading extension or unsupported format (e.g., WebP or JPEG bytes saved as `.png`), transcode safely via an offscreen `<canvas>` fallback and surface clear, per-file Spanish error messages if decoding still fails.
   - Preserve privacy claims strictly: never upload user files or telemetry to external servers; keep all processing in browser memory/Web Workers.

---

## 4. Modern Native UI & Spanish Copy Consistency

1. Prefer native `<dialog closedby="any">` and Popover API over custom modal backdrops.
2. Normalize Spanish UI labels (buttons, section headings, tooltips, toasts) to **sentence case** (*«Unir archivos»*, *«Guardar PDF organizado»*, *«Procesar y descargar»*) rather than English Title Case.
3. Keep version badges (`index.html`), `CACHE_VERSION` (`sw.js`), `manifest.json`, and `README.md` synchronized in every release commit.

---

## 5. Pre-Release Verification Gate (Static + Live Browser)

Before committing or pushing any release:

1. **Automated Static Audit Script**:
   - Run the zero-dependency static auditor [audit_spa.mjs](./scripts/audit_spa.mjs) against the repository root:
     ```bash
     node ~/.gemini/config/skills/local-first-pwa-spa/scripts/audit_spa.mjs [target-dir]
     ```
   - Confirms: zero duplicate HTML `id`s, zero dangling literal `getElementById()` calls, valid JS syntax (`node --check` on every inline `<script>` block and `sw.js`), zero `cdn.tailwindcss.com`, `integrity` + `crossorigin` on every external script/modulepreload, zero external `<img>` hotlinks (and all local `<img>` files present on disk and precached in `sw.js`), no vulnerable `pdf.js 3.x` / missing `isEvalSupported: false`, no `no-cors` precaching in `sw.js`, `updateViaCache: 'none'`, version parity between `index.html` and `sw.js`, valid `manifest.json` icons ordered with PNGs before any SVG `sizes: "any"` (plus `192x192` maskable coverage and local favicon hint when `icons/icon.svg` exists), and `LICENSE` vs `README.md` parity.

2. **Live End-to-End Browser Verification**:
   - Serve the repo locally over HTTP (`python3 -m http.server`) and inspect in a real browser (e.g., `browse` MCP):
     - Confirm `200 OK` on every CDN script/module/worker, zero console errors, zero SRI failures, and zero CDN warnings.
     - Exercise core interactive flows with real fixture files (upload, canvas/preview rendering, export/download).
     - Clean up any temporary HTTP server, test tabs, and `/tmp` fixtures immediately after verification.

3. **Post-Deploy PWA Check**:
   - Fetch live `https://<domain>/sw.js` to confirm GitHub Pages serves the new `CACHE_VERSION`, and verify the installed PWA triggers the update pill and continues rendering files offline after activation.

---

## 6. GitHub Pages, Custom Domain & Release Hygiene

1. **Branch, Tag & Repo Hygiene**:
   - Serve GitHub Pages from `main` (`/`); delete temporary feature/release branches after fast-forward merging into `main`, and keep Git tags/Releases aligned with the app version.
   - Never commit personal planning notes (`MEJORAS.md`), temporary build configs, or local test fixtures—keep them ignored in `.gitignore`.
   - Keep license declarations 100 % consistent across `LICENSE`, GitHub sidebar detection, `README.md`, and in-app credits.
2. **Custom Domain Migration**:
   - Verify DNS `CNAME` points to `<user>.github.io.`, pull the auto-generated `CNAME` commit, enable `Enforce HTTPS` once the certificate provisions, and verify `301` redirect from `github.io` + `200` on the custom domain.
   - If keeping a historical Google Sites / legacy mirror, mark it non-indexable to avoid SEO cannibalization.
