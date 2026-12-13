# Agent Skills (`pfelipm/skills`)

Colección abierta de **Agent Skills** reutilizables (estándar `skills/<nombre>/SKILL.md` + scripts de auditoría) para agentes de desarrollo como **Antigravity**, **Claude Code**, **Codex** o **Cursor**.

## Skills disponibles

| Skill | Descripción | Scripts incluidos |
| :--- | :--- | :--- |
| [`local-first-pwa-spa`](./skills/local-first-pwa-spa) | Estándar de seguridad, dependencias CDN+SRI, Tailwind compilado, Service Worker offline atómico, UX dual de actualización PWA, detección binaria por *magic bytes*, verificación pre-lanzamiento e higiene de publicación en GitHub Pages para SPAs/PWAs 100 % cliente. | [`scripts/audit_spa.mjs`](./skills/local-first-pwa-spa/scripts/audit_spa.mjs) (auditor estático en Node.js puro, cero dependencias) |

## Cómo instalar una skill

### Opción 1: Pídeselo directamente a tu agente (recomendada)

```text
Revisa la skill local-first-pwa-spa en https://github.com/pfelipm/skills
(incluyendo SKILL.md y scripts/audit_spa.mjs). Si todo es correcto, instálala
en mi configuración global de skills y úsala para auditar este proyecto.
```

### Opción 2: Instalación por línea de comandos (`npx skills`)

```bash
npx skills add pfelipm/skills --skill local-first-pwa-spa
```

### Opción 3: Instalación manual

Copia la carpeta `skills/local-first-pwa-spa/` en el directorio de skills de tu herramienta (por ejemplo `~/.gemini/config/skills/` en Antigravity para uso global, o `.agents/skills/` dentro de un proyecto concreto).

Una vez instalada, puedes lanzar el auditor estático en cualquier momento sobre la raíz de tu SPA/PWA:

```bash
node ~/.gemini/config/skills/local-first-pwa-spa/scripts/audit_spa.mjs
```

> [!NOTE]
> **Buena práctica de seguridad:** antes de instalar cualquier skill de terceros —especialmente si incluye scripts ejecutables como `audit_spa.mjs`—, inspecciona su contenido o pide a tu agente que lo audite primero.

## Licencia

Distribuido bajo licencia **MIT**. Consulta el archivo [LICENSE](./LICENSE) para más detalles.

---
Mantenido por **[Pablo Felip](https://www.linkedin.com/in/pfelipm/)**.
