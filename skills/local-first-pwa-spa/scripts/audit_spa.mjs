#!/usr/bin/env node
/**
 * Static pre-release auditor for local-first Single-File SPAs & PWAs.
 * Usage: node audit_spa.mjs [targetDir]
 */
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { execFileSync } from 'node:child_process';

const targetDir = path.resolve(process.argv[2] || process.cwd());
const indexPath = path.join(targetDir, 'index.html');
const swPath = path.join(targetDir, 'sw.js');
const manifestPath = path.join(targetDir, 'manifest.json');
const licensePath = path.join(targetDir, 'LICENSE');
const readmePath = path.join(targetDir, 'README.md');

const failures = [];
const warnings = [];
const passes = [];

const ok = (msg) => passes.push(`✓ ${msg}`);
const warn = (msg) => warnings.push(`⚠ ${msg}`);
const fail = (msg) => failures.push(`✗ ${msg}`);

if (!fs.existsSync(indexPath)) {
    console.error(`Error: index.html not found in ${targetDir}`);
    process.exit(1);
}

const html = fs.readFileSync(indexPath, 'utf8');

// 1. Static HTML IDs (strip comments, script bodies, and style bodies while keeping style opening tags)
const strippedHtml = html
    .replace(/<!--[\s\S]*?-->/g, '')
    .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, '')
    .replace(/<style\b([^>]*)>[\s\S]*?<\/style>/gi, '<style$1></style>');

const idCounts = new Map();
for (const m of strippedHtml.matchAll(/\bid\s*=\s*(["'])([^"']+)\1/gi)) {
    const id = m[2];
    idCounts.set(id, (idCounts.get(id) || 0) + 1);
}
const duplicateIds = [...idCounts.entries()].filter(([, c]) => c > 1);
if (duplicateIds.length === 0) {
    ok(`Static HTML IDs unique (${idCounts.size} IDs)`);
} else {
    fail(`Duplicate HTML IDs found: ${duplicateIds.map(([id, c]) => `${id} (${c}x)`).join(', ')}`);
}

// 2. Extract inline <script> blocks, check JS syntax with `node --check`, and inspect getElementById calls
const scriptTagRegex = /<script\b([^>]*)>([\s\S]*?)<\/script>/gi;
const inlineScripts = [];
const externalScriptTags = [];

for (const m of html.matchAll(scriptTagRegex)) {
    const attrs = m[1] || '';
    const body = m[2] || '';
    const srcMatch = attrs.match(/\bsrc\s*=\s*(["'])([^"']+)\1/i);
    if (srcMatch) {
        externalScriptTags.push({ attrs, url: srcMatch[2], tag: 'script' });
    } else if (body.trim().length > 0) {
        const isModule = /\btype\s*=\s*(["'])module\1/i.test(attrs);
        inlineScripts.push({ body, isModule });
    }
}

// Collect dynamically assigned IDs inside JS strings/DOM ops to avoid false positives
const allInlineJs = inlineScripts.map((s) => s.body).join('\n');
const dynamicIds = new Set();
for (const m of allInlineJs.matchAll(/\bid\s*=\s*(["'])([A-Za-z0-9_-]+)\1/g)) dynamicIds.add(m[2]);
for (const m of allInlineJs.matchAll(/\.id\s*=\s*(["'])([A-Za-z0-9_-]+)\1/g)) dynamicIds.add(m[2]);
for (const m of allInlineJs.matchAll(/setAttribute\(\s*(["'])id\1\s*,\s*(["'])([A-Za-z0-9_-]+)\2\s*\)/g)) dynamicIds.add(m[3]);

const checkedIds = new Set();
const missingIds = new Set();
for (const m of allInlineJs.matchAll(/document\.getElementById\(\s*(["'])([^"']+)\1\s*\)/g)) {
    const id = m[2];
    checkedIds.add(id);
    if (!idCounts.has(id) && !dynamicIds.has(id)) {
        missingIds.add(id);
    }
}
if (missingIds.size === 0) {
    ok(`getElementById literal references resolved (${checkedIds.size} unique IDs checked)`);
} else {
    fail(`Dangling getElementById references: ${[...missingIds].join(', ')}`);
}

// Validate inline script syntax via `node --check`
const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'audit-spa-'));
try {
    let syntaxErrors = 0;
    inlineScripts.forEach((script, idx) => {
        const ext = script.isModule ? 'mjs' : 'js';
        const tmpFile = path.join(tmpDir, `inline_${idx}.${ext}`);
        fs.writeFileSync(tmpFile, script.body, 'utf8');
        try {
            execFileSync(process.execPath, ['--check', tmpFile], { stdio: 'pipe' });
        } catch (err) {
            syntaxErrors++;
            fail(`Syntax error in inline <script> #${idx + 1} (.${ext}): ${(err.stderr || err.message).toString().trim()}`);
        }
    });
    if (syntaxErrors === 0) {
        ok(`node --check passed on ${inlineScripts.length} inline <script> block(s)`);
    }
} finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
}

// 3. Supply-chain & CDN audit (Tailwind Play CDN, HTTPS, SRI, CORS, PDF.js hardening)
if (/cdn\.tailwindcss\.com/i.test(html)) {
    fail('index.html references Tailwind Play CDN (cdn.tailwindcss.com) — compile static CSS for production');
} else {
    ok('No Tailwind Play CDN in index.html');
}

const externalLinkTags = [];
for (const m of html.matchAll(/<link\b([^>]*)>/gi)) {
    const attrs = m[1] || '';
    const hrefMatch = attrs.match(/\bhref\s*=\s*(["'])([^"']+)\1/i);
    const relMatch = attrs.match(/\brel\s*=\s*(["'])([^"']+)\1/i);
    if (!hrefMatch || !relMatch) continue;
    const rel = relMatch[2].toLowerCase();
    if (/^(stylesheet|modulepreload|preload)$/.test(rel) && /^https?:\/\//i.test(hrefMatch[2])) {
        externalLinkTags.push({ attrs, url: hrefMatch[2], tag: `link[rel=${rel}]` });
    }
}

const externalAssets = [...externalScriptTags.filter((t) => /^https?:\/\//i.test(t.url)), ...externalLinkTags];
let sriIssues = 0;
for (const asset of externalAssets) {
    if (asset.url.startsWith('http://')) {
        fail(`Insecure HTTP asset (${asset.tag}): ${asset.url}`);
        sriIssues++;
    }
    if (!/\bintegrity\s*=\s*(["'])sha(256|384|512)-[A-Za-z0-9+/=]+\1/i.test(asset.attrs)) {
        fail(`Missing valid SRI integrity attribute on ${asset.tag}: ${asset.url}`);
        sriIssues++;
    }
    if (!/\bcrossorigin\s*=\s*(["'])anonymous\1/i.test(asset.attrs)) {
        fail(`Missing crossorigin="anonymous" on ${asset.tag}: ${asset.url}`);
        sriIssues++;
    }
    if (/@latest\b/i.test(asset.url)) {
        warn(`Unpinned @latest version on ${asset.tag}: ${asset.url}`);
    }
}
if (sriIssues === 0) {
    ok(`All ${externalAssets.length} external script/preload asset(s) use HTTPS + CORS + SRI`);
}

if (/pdf\.js\/3\.|pdfjs-dist@3\./i.test(html)) {
    fail('Outdated PDF.js 3.x detected (affected by CVE-2024-4367) — upgrade to PDF.js 4.x+ ESM');
}
if (/pdfjsLib\.getDocument|getDocument\s*\(/i.test(allInlineJs)) {
    if (/isEvalSupported\s*:\s*false/.test(allInlineJs)) {
        ok('PDF.js hardening present (isEvalSupported: false)');
    } else {
        fail('PDF.js getDocument() detected without isEvalSupported: false');
    }
}

// Static <img> hotlink & local image check
const localImgPaths = [];
let imgIssues = 0;
for (const m of strippedHtml.matchAll(/<img\b([^>]*)>/gi)) {
    const attrs = m[1] || '';
    const srcMatch = attrs.match(/\bsrc\s*=\s*(["'])([^"']+)\1/i);
    if (!srcMatch) continue;
    const src = srcMatch[2].trim();
    if (/^https?:\/\//i.test(src)) {
        fail(`External <img> hotlink detected (localize as ./icons/*.webp and precache in APP_SHELL): ${src}`);
        imgIssues++;
    } else if (!/^(data:|blob:)/i.test(src)) {
        localImgPaths.push(src);
        const resolvedImg = path.join(targetDir, src);
        if (!fs.existsSync(resolvedImg)) {
            fail(`Missing local static <img> file on disk: ${src}`);
            imgIssues++;
        }
    }
}
if (imgIssues === 0) {
    ok(`No external <img> hotlinks (${localImgPaths.length} local static image(s) verified on disk)`);
}

// 4. Service Worker & PWA checks
if (fs.existsSync(swPath)) {
    const sw = fs.readFileSync(swPath, 'utf8');
    try {
        execFileSync(process.execPath, ['--check', swPath], { stdio: 'pipe' });
        ok('node --check passed on sw.js');
    } catch (err) {
        fail(`Syntax error in sw.js: ${(err.stderr || err.message).toString().trim()}`);
    }

    if (/cdn\.tailwindcss\.com/i.test(sw)) {
        fail('sw.js references Tailwind Play CDN (cdn.tailwindcss.com)');
    }
    if (/mode\s*:\s*['"]no-cors['"]|NO_CORS_CDN_ASSETS/i.test(sw)) {
        fail('sw.js uses no-cors / opaque CDN precaching — switch to CORS + SRI assets');
    } else {
        ok('sw.js has no no-cors / opaque precaching');
    }

    if (/serviceWorker\.register\(/.test(allInlineJs)) {
        if (/updateViaCache\s*:\s*['"]none['"]/.test(allInlineJs)) {
            ok("Service Worker registration uses updateViaCache: 'none'");
        } else {
            warn("Service Worker registration missing updateViaCache: 'none'");
        }
    }

    // Check every external runtime script/modulepreload is precached in sw.js
    const uncached = [];
    for (const asset of externalAssets) {
        if (!sw.includes(asset.url)) uncached.push(asset.url);
    }
    if (uncached.length === 0) {
        ok('All external CDN scripts/modules in index.html are precached in sw.js');
    } else {
        warn(`External CDN asset(s) missing from sw.js precache: ${uncached.join(', ')}`);
    }

    // Check local static <img> assets are precached in sw.js
    if (localImgPaths.length > 0) {
        const uncachedImgs = localImgPaths.filter((src) => {
            const cleanSrc = src.replace(/^\.\//, '');
            return !sw.includes(src) && !sw.includes(cleanSrc);
        });
        if (uncachedImgs.length === 0) {
            ok(`All ${localImgPaths.length} local static <img> asset(s) precached in sw.js`);
        } else {
            warn(`Local static <img> asset(s) missing from sw.js precache: ${uncachedImgs.join(', ')}`);
        }
    }

    // Version parity between index.html and sw.js
    const swVerMatch = sw.match(/CACHE_VERSION\s*=\s*['"][^'"]*?(v\d+\.\d+\.\d+(?:-[A-Za-z0-9.]+)?)['"]/);
    const appVerMatch = html.match(/APP_VERSION\s*=\s*['"](v\d+\.\d+\.\d+(?:-[A-Za-z0-9.]+)?)['"]/);
    if (swVerMatch && appVerMatch) {
        if (swVerMatch[1] === appVerMatch[1]) {
            ok(`Version parity OK: index.html (${appVerMatch[1]}) === sw.js (${swVerMatch[1]})`);
        } else {
            fail(`Version mismatch: index.html has ${appVerMatch[1]} but sw.js CACHE_VERSION has ${swVerMatch[1]}`);
        }
    }
} else {
    warn('sw.js not found (skipping Service Worker checks)');
}

// 5. Manifest & icon file checks
if (fs.existsSync(manifestPath)) {
    try {
        const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
        const missingFields = ['name', 'short_name', 'start_url', 'display'].filter((f) => !manifest[f]);
        if (missingFields.length > 0) {
            warn(`manifest.json missing recommended field(s): ${missingFields.join(', ')}`);
        }
        const icons = Array.isArray(manifest.icons) ? manifest.icons : [];
        const missingIcons = icons
            .map((ic) => ic.src)
            .filter((src) => src && !/^https?:\/\//i.test(src) && !fs.existsSync(path.join(targetDir, src)));
        if (missingIcons.length === 0) {
            ok(`manifest.json valid (${icons.length} icon(s) verified on disk)`);
        } else {
            fail(`manifest.json references missing icon file(s): ${missingIcons.join(', ')}`);
        }

        if (icons.length > 0) {
            const isSvgIcon = (ic) => ic && (String(ic.type || '').toLowerCase() === 'image/svg+xml' || /\.svg(?:[?#]|$)/i.test(String(ic.src || '')));
            const isPngIcon = (ic) => ic && (String(ic.type || '').toLowerCase() === 'image/png' || /\.png(?:[?#]|$)/i.test(String(ic.src || '')));
            const firstSvgIdx = icons.findIndex(isSvgIcon);
            const lastPngIdx = icons.reduce((last, ic, idx) => (isPngIcon(ic) ? idx : last), -1);
            if (firstSvgIdx !== -1 && lastPngIdx !== -1 && firstSvgIdx < lastPngIdx) {
                fail('manifest.json lists an SVG icon before PNG icons — place 192x192/512x512 PNG icons first and SVG (sizes: "any") last to avoid blank Chromium omnibox PWA icons');
            } else {
                ok('manifest.json icon ordering OK (PNG icons precede any SVG entry)');
            }

            const hasMaskable = icons.some((ic) => /\bmaskable\b/i.test(String(ic.purpose || '')));
            const hasMaskable192 = icons.some((ic) => /\bmaskable\b/i.test(String(ic.purpose || '')) && /\b192x192\b/i.test(String(ic.sizes || '')));
            if (hasMaskable && !hasMaskable192) {
                warn('manifest.json defines maskable icon(s) without a 192x192 maskable entry — add a 192x192 maskable PNG for consistent small-surface icon rendering');
            }
        }
    } catch (err) {
        fail(`Invalid JSON in manifest.json: ${err.message}`);
    }
}

if (fs.existsSync(path.join(targetDir, 'icons', 'icon.svg'))) {
    const usesInlineSvgFavicon = /<link\b[^>]*\brel\s*=\s*(["'])[^"']*\bicon\b[^"']*\1[^>]*\bhref\s*=\s*(["'])data:image\/svg\+xml/i.test(strippedHtml)
        || /<link\b[^>]*\bhref\s*=\s*(["'])data:image\/svg\+xml[^>]*\brel\s*=\s*(["'])[^"']*\bicon\b/i.test(strippedHtml);
    if (usesInlineSvgFavicon) {
        warn('index.html uses an inline data:image/svg+xml favicon while icons/icon.svg exists — link ./icons/icon.svg instead');
    }
}

// 6. License parity check (LICENSE vs README.md)
if (fs.existsSync(licensePath) && fs.existsSync(readmePath)) {
    const lic = fs.readFileSync(licensePath, 'utf8');
    const readme = fs.readFileSync(readmePath, 'utf8');
    if (/GNU AFFERO GENERAL PUBLIC LICENSE/i.test(lic)) {
        const mentionsAgpl = /AGPL/i.test(readme);
        const mentionsMit = /\bMIT\b/.test(readme);
        if (mentionsAgpl && !mentionsMit) {
            ok('License parity OK (GNU AGPL v3.0 in LICENSE and README.md)');
        } else if (mentionsMit && !mentionsAgpl) {
            fail('License mismatch: LICENSE is GNU AGPL but README.md mentions MIT');
        }
    }
}

// Output summary
console.log(`\nSPA/PWA Static Audit — ${targetDir}\n`);
for (const p of passes) console.log(p);
for (const w of warnings) console.log(w);
for (const f of failures) console.log(f);
console.log(`\nSummary: ${passes.length} passed, ${warnings.length} warning(s), ${failures.length} failure(s).`);

process.exit(failures.length > 0 ? 1 : 0);
