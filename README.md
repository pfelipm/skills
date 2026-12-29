![Agent Skills — pfelipm/skills](./assets/banner.webp)

# Agent Skills (`pfelipm/skills`)

Colección abierta de **Agent Skills** reutilizables (estándar `skills/<nombre>/SKILL.md` + scripts auxiliares) para agentes de desarrollo como **Antigravity**, **Claude Code**, **Codex** o **Cursor**.

## Skills disponibles

| Skill | Descripción | Scripts incluidos |
| :--- | :--- | :--- |
| [`archive-web-article`](./skills/archive-web-article) | Archivo fiel de artículos web publicados (WordPress REST API o HTML/Defuddle) en Google Drive como **Google Doc nativo sin páginas** con imágenes originales y GIF animados incrustados, respaldo de originales en `images/` o `imágenes/`, estilizado editorial automático de leyendas y citas, verificación visual en un único PDF y sincronización opcional con Notion (TL;DR, guión y enlaces). | [`scripts/wp_to_gdocs_md.py`](./skills/archive-web-article/scripts/wp_to_gdocs_md.py) (conversor WP → Markdown/PNG y preservación de GIF) · [`scripts/build_caption_batch.py`](./skills/archive-web-article/scripts/build_caption_batch.py) (estilizado atómico de leyendas y citas en Google Docs) |
| [`local-first-pwa-spa`](./skills/local-first-pwa-spa) | Estándar de seguridad, dependencias CDN+SRI, Tailwind compilado, Service Worker offline atómico, UX dual de actualización PWA, detección binaria por *magic bytes*, verificación pre-lanzamiento e higiene de publicación en GitHub Pages para SPAs/PWAs 100 % cliente. | [`scripts/audit_spa.mjs`](./skills/local-first-pwa-spa/scripts/audit_spa.mjs) (auditor estático en Node.js puro, cero dependencias) |
| [`prepare-blog-article`](./skills/prepare-blog-article) | Preparación integral de artículos de blog antes de publicar: guía de voz/esquema, **Google Doc nativo sin páginas** en Drive con subcarpeta `images/` o `imágenes/`, portada editorial 16:9 sin texto, diagramas SVG→PNG→WebP, capturas reales con navegador, estilizado uniforme de leyendas y registro opcional en Notion. Complementaria a `archive-web-article`. | [`scripts/style_doc_captions.py`](./skills/prepare-blog-article/scripts/style_doc_captions.py) (generador de operaciones `gdocs mutate batch` para pies de imagen) |

### Requisitos previos de `archive-web-article`

- Plugins/CLIs de Google Workspace autenticados: **`gdrive`** y **`gdocs`**.
- Herramientas locales: **Python 3** con **Pillow** (`PIL`), `curl`, `file` y **`pdftoppm`** (Poppler).
- **Opcional:** servidor MCP de **Notion** (solo si quieres sincronizar TL;DR, guión y enlaces con una ficha de proyecto).

### Requisitos previos de `local-first-pwa-spa`

- **Node.js (v18+ con soporte ESM):** necesario para ejecutar el auditor estático sin dependencias (`scripts/audit_spa.mjs`, incluido `node --check`) y `npx tailwindcss@...` para compilar Tailwind CSS de forma estática.
- Herramientas locales: **`curl`** y **`openssl`** (cálculo real de hashes SRI `sha384`) y **Python 3** (o cualquier servidor HTTP estático local como `python3 -m http.server`) para la verificación previa al lanzamiento.
- **Opcional:** automatización de navegador (p. ej., subagente `browser`, `browse` MCP, Chrome DevTools MCP o Playwright) para la verificación *end-to-end* en vivo y las comprobaciones de Service Worker / PWA.

### Requisitos previos de `prepare-blog-article`

- Plugins/CLIs de Google Workspace autenticados: **`gdrive`** y **`gdocs`**.
- Herramientas locales: **Python 3** con **Pillow** (`PIL`) y **`rsvg-convert`** (librsvg).
- **Opcional:**
  - **Generación de imágenes** (p. ej., subagente `image-generator` o equivalente) para la portada editorial 16:9 sin texto.
  - **Automatización de navegador** (p. ej., subagente `browser`, Playwright o Chrome DevTools MCP) para las capturas web reales de comparativas y trípticos.
  - **`curl`** si se parte de una entrega anterior ya publicada en web.
  - Servidor MCP de **Notion** (seguimiento de la ficha de proyecto) y un archivo local `local-anchors.md` junto a `SKILL.md` (no versionado) para guardar tus propios IDs de Drive, guía de estilo y esquema de Notion.

## Cómo instalar una skill

### Opción 1: Pídeselo directamente a tu agente (recomendada)

```text
Revisa la skill local-first-pwa-spa en https://github.com/pfelipm/skills
(incluyendo SKILL.md y scripts/audit_spa.mjs). Si todo es correcto, instálala
en mi configuración global de skills y úsala para auditar este proyecto.
```

### Opción 2: Instalación por línea de comandos (`npx skills`)

```bash
# Instalar una skill concreta
npx skills add pfelipm/skills --skill archive-web-article
npx skills add pfelipm/skills --skill local-first-pwa-spa
npx skills add pfelipm/skills --skill prepare-blog-article
```

### Opción 3: Instalación manual

Copia la carpeta `skills/<nombre>/` en el directorio de skills de tu herramienta (por ejemplo `~/.gemini/config/skills/` en Antigravity para uso global, o `.agents/skills/` dentro de un proyecto concreto).

Una vez instalada `local-first-pwa-spa`, puedes lanzar su auditor estático en cualquier momento sobre la raíz de tu SPA/PWA:

```bash
node ~/.gemini/config/skills/local-first-pwa-spa/scripts/audit_spa.mjs
```

> [!NOTE]
> **Buena práctica de seguridad:** antes de instalar cualquier skill de terceros —especialmente si incluye scripts ejecutables—, inspecciona su contenido o pide a tu agente que lo audite primero.

## Licencia

Distribuido bajo licencia **MIT**. Consulta el archivo [LICENSE](./LICENSE) para más detalles.

---
Mantenido por **[Pablo Felip](https://www.linkedin.com/in/pfelipm/)**.
