# web-presentation

[简体中文](./README.md) | English

`web-presentation` is an AI-native presentation authoring platform designed for creating slide decks, visual cards, thematic report pages, and data explanation graphics. It represents slide contents as code, consolidates media assets, components, themes, and styles into reusable workspace libraries, and provides immediate feedback through a Vue 3, Vite, and Runtime preview pipeline—empowering AI to excel at structured content generation, iterative layout refinement, styling adaptations, and multi-scenario asset reuse.

[Website](https://wp.llmxpm.com/) · [Showcases](https://wp.llmxpm.com/showcases.html) · [User Docs](https://wp.llmxpm.com/docs/user/)

![Platform architecture: Editor, Backend, Runtime, and Renderer](./docs/assets/platform-architecture.en.svg)

## Key Features

- **Customizable Brand Styles**: Configure logos, typography, color palettes, aspect ratios, and multi-dimensional design tokens to meet specific organizational and enterprise branding requirements.
- **Consistent Style & Quality**: Enforce visual consistency across slide decks and pages through component reuse and structured design conventions.
- **Accessible Model Requirements**: Support custom models—models comparable to DeepSeek V4 Flash deliver viable drafts, while DeepSeek V4 Pro grade models produce polished, presentation-ready results.
- **Ultra-Low Cost**: Generate a complete 10-slide presentation for under ¥1 (~$0.15 USD).

## Core Capabilities

- **AI-Native Authoring**: Express page content as code and structured configurations; the workspace-scoped Content Assistant inspects and mutates business objects across projects via fixed general-purpose tools, with per-target permission checks and confirmation gates.
- **Automated Layout Diagnostics**: Performs DOM-based automated detection for common AI layout defects (overflow, awkward text wrapping, element overlap) to enable autonomous AI self-healing. Page creation and source edits can optionally attach a diagnostic screenshot captured in the same attempt.
- **Asset Abstraction & Reuse**: Accumulate media, components, themes, styles, typography, audio, and 3D GLB models in workspace libraries so decks, visual cards, and report pages share a unified design foundation.
- **Scene Orchestration & Presentation Audio**: `usePageScene.v1` is the sole in-page orchestration entry point for visual sequences, async tasks, SVG strokes, particles, and 3D model clips—playing forward only and aggregating real completion. Schema 4 slideshow configuration (`manual` / `timer` / `scene_end`), Presenter v5 sync, narration, and `AudioBus` cues power live playback, while screenshots, PDF/PPTX exports, and print use independent static presentation. See [Scene Development](./docs/developer/runtime/scene-development.md).
- **Constrained Visual Editing**: Inspect Vue container hierarchies alongside rendered outputs to modify static text, component props, and controlled Tailwind styles via structured form controls.
- **Rapid Visual Feedback & Delivery**: Runtime loads pages, components, and configuration bundles via Vue 3 and Vite for live iframe preview, remote Chromium screenshots, editable PPTX exports, and standalone production builds.
- **Workspace Collaboration**: Supports in-app invitations, viewer and editor roles, ownership transfer, and optimistic concurrency checks on save. New grants are disabled by default; review the [Workspace Guide](./docs/user/workflows/team-and-workspace.md) before enabling a pilot.
- **Isolated Visual Tooling & Open Model Integration**: Handles vision analysis via stateless single-turn calls and background image generation tasks, ingesting results into workspace storage. Chat models sync from Models.dev or connect via custom OpenAI-compatible endpoints; image generation uses dedicated providers and credentials.
- **Platform Backup & Recovery**: Under **Settings & Admin → Platform Management → Backup & Recovery**, store an independent recovery key to run manual or scheduled encrypted backups of SQLite/PostgreSQL databases and local/S3 files. Standard SQLite Lite local-storage deployments support in-app restore with atomic cutover and rollback. See [Application Backup Guide](./docs/deployment/operations/application-backup.md).
- **Self-Hosted & Private Deployment**: Deploy via a single all-in-one SQLite Lite container or multi-service Docker Compose topologies, keeping data, keys, and release workflows under your control.

## Product Positioning

Existing AI slide generation skills and tools demonstrate that AI excels at structuring content, visual layout generation, and code-based expressions.

| Approach | Typical Output | Key Advantages | Typical Boundaries / Limitations |
| :--- | :--- | :--- | :--- |
| HTML deck skills | Single-file HTML presentations | Consistent style, lightweight delivery, great for talks and cover/image extensions | Oriented toward one-off file generation; lacks team asset management, permissions, versioning, and object reference models |
| Native PPTX skills | Editable `.pptx` files | Preserves PowerPoint native shapes, text, charts, animations, and template replication | Emphasizes final PPTX fidelity; runtime capabilities and cross-project asset reuse are outside scope |
| Frontend slides skills | Zero-dependency HTML / Web slides | In-browser preview, rich styling, responsive design, smooth animations | Centered on local developer workflows; limited project-level context and long-term asset accumulation |
| `web-presentation` | Platformized pages, components, assets, and build artifacts | Workspace asset management, AI context injection, Runtime preview & build engine, multi-tenant isolation, self-hosted deployment | Tailored for ongoing projects and institutional asset reuse rather than a quick one-shot file export |

`web-presentation` is neither a one-off PPT prompt script nor a simple HTML-to-PPTX conversion utility. It is an **AI-native presentation platform** that treats media, components, themes, styles, and typography as reusable workspace assets, expresses slide content as code, and enables continuous accumulation and reuse across decks and media types.

## Architecture & Components

| Component | Role | Description |
| :--- | :--- | :--- |
| Editor | Authoring Studio | Web interface for managing workspaces, projects, pages, components, media assets, themes, and styles; includes code editor, form-based visual editor, AI assistant sidebar, and real-time preview |
| Backend | Control Plane | Manages authentication, permissions, workspaces, projects, pages, components, assets, themes, styles, AI agent orchestration, render scheduling, and artifact storage |
| Runtime | Preview & Build Engine | Vue 3 + Vite service rendering pages and components; handles live preview, screenshot host protocols, layout diagnostics, and static production builds |
| Renderer | Headless Browser Worker | Standalone asynchronous Playwright service for capturing high-fidelity screenshots and layout diagnostic scripts |
| Infra | Deployment & Infrastructure | Official Docker images, Docker Compose templates, backup/restore scripts, and runtime environment specifications |
| CLI | Command Line & Agent Skill | Dedicated repository [web-presentation-cli](https://github.com/LLMxPM/web-presentation-cli) provides the official `wp` CLI, dedicated API client, and agent skills |
| MCP | Remote MCP Server | Dedicated repository [web-presentation-mcp](https://github.com/LLMxPM/web-presentation-mcp) provides standard MCP protocol services (Work in progress) |

For detailed architecture, component boundaries, and local development workflows, refer to the [Developer Documentation](https://wp.llmxpm.com/docs/developer/).

## Showcase

![Showcases](./docs/assets/案例.png)

Interactive Showcase: [View Live Showcase](https://wp.llmxpm.com/showcases.html)

All showcase presentations were generated using models like DeepSeek V4 Pro and Mimo v2.5 Pro at a total generation cost under ¥1 (~$0.15 USD) each.

## Online Demo

Open the [public Demo](https://wp-demo.inputloom.com). Trial credentials and AI configuration instructions are in the [Demo Guide](https://wp.llmxpm.com/docs/user/demo-guide.html).

## Quick Deployment

For individuals and small teams, we recommend the **SQLite Lite** edition: a single container bundling Backend, Editor, Runtime, Renderer (with Chromium), and reverse proxy gateway, using SQLite and in-process runtime storage. Administrator credentials and encryption keys are automatically generated on first launch.

With Docker installed and port `8080` available, run:

```bash
docker run -d \
  --name web-presentation \
  --restart unless-stopped \
  -p 8080:80 \
  -v web-presentation-lite-data:/app/backend/data \
  -v web-presentation-lite-backups:/app/backups \
  llmxpm/web-presentation:sqlite-lite

docker logs web-presentation
```

After the container starts, open `http://127.0.0.1:8080` and log in with username `admin` and the generated password from the container logs. The database, uploaded media, screenshots, build artifacts, and encryption keys are stored in `web-presentation-lite-data`; encrypted application backups are stored in `web-presentation-lite-backups`. Always retain and back up both volumes during upgrades.

For LAN or custom domain deployments, use the [Compose template](./deploy/compose/compose.sqlite-lite.yml) and configure `BACKEND_PUBLIC_BASE_URL`, `RUNTIME_PUBLIC_BASE_URL`, and `CORS_ORIGINS`. `PREVIEW_ORIGIN_ISOLATION_ENABLED=true` is enabled by default so previews and private builds run on a separate hostname while business cookies stay host-only and excluded from preview CORS. Trusted private deployments without DNS can explicitly disable isolation using the [single-IP LAN configuration](./docs/deployment/lite/README.md#局域网单-ip-访问无域名).

Feiniu fnOS NAS users can install via the App Center or Docker Manager by following the [fnOS Deployment Guide](./docs/deployment/lite/fnos.md). The app package exposes IPv4 ports only and requires configuring a preview endpoint on fresh installs. Review the [fnOS Privacy Policy & Terms](./deploy/fnos/web-presentation/app/docker/fnos-privacy.html) before connecting external models.

## Documentation

| Document | Overview |
| :--- | :--- |
| [User Guide](https://wp.llmxpm.com/docs/user/) | Getting started, AI co-creation, workspace asset management, and export |
| [Quick Deployment](https://wp.llmxpm.com/docs/deployment/lite/) | Single-container SQLite Lite deployment for Docker, fnOS, and Synology |
| [Deployment Guide](https://wp.llmxpm.com/docs/deployment/) | Architecture options, production Compose, environment setup, backup/recovery, and troubleshooting |
| [Developer Guide](https://wp.llmxpm.com/docs/developer/) | Local development, system architecture, API specifications, Runtime, and testing |
| [Slideshow & Runtime Contract](./docs/developer/runtime/slideshow-contract.md) | Current slideshow configuration, playback behavior, and code entry points |

## Repository Structure

```text
web-presentation/
├── backend/                 # Backend control plane service
├── editor/                  # Editor authoring studio
├── runtime/                 # Presentation/page runtime engine (Vue 3 + Vite)
├── renderer/                # Remote headless Chromium rendering service
├── packages/                # Shared cross-service contract libraries
├── tests/                   # Monorepo contract tests and E2E smoke suites
├── docs/                    # User manuals, deployment guides, developer docs, and assets
├── scripts/                 # Development, testing orchestration, and contract linting scripts
└── deploy/                  # Compose templates, Dockerfiles, and backup/restore scripts
```

## License

The top-level code in this repository is licensed under the Apache License 2.0. See [LICENSE](./LICENSE).

`runtime/` contains the presentation runtime service and is licensed under the GNU Affero General Public License v3.0 (AGPLv3) as declared in its directory. See [runtime/LICENSE](./runtime/LICENSE).

External agent integration code is hosted in dedicated sibling repositories: [web-presentation-cli](https://github.com/LLMxPM/web-presentation-cli) (official `wp` CLI, dedicated API client, and agent skills) and [web-presentation-mcp](https://github.com/LLMxPM/web-presentation-mcp) (MCP server, work in progress). The core repository maintains the platform APIs, architecture, and integration contracts.
