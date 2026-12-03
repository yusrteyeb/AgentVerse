# frontend/

**Owner:** Chedly Belkhiria

Web UI of AgentVerse: React 18 + TypeScript + Vite, react-router-dom, plain CSS with design tokens. All UI text is in French.
The UI **only talks to the Projects Service**, through `/api`.

## Commands (PowerShell, from `frontend/`)

```powershell
npm install            # once (Node 20.19+ / 22.12+)
npm run dev            # http://localhost:5173 (strict port), /api proxied to http://localhost:8001
npm run build          # type-check (tsc -b) + production build into dist/
npm run preview        # serve dist/ on http://localhost:4173
npm run lint           # oxlint (rules-of-hooks, react-refresh, typescript)
npx tsc --noEmit -p tsconfig.app.json   # type-check only
```

For data in dev mode, start the Projects Service on :8001 (see `projects-service/README.md`). For report downloads, also start the Report Service on :8003.

## API proxy

| Where | `/api/...` goes to |
|---|---|
| `npm run dev` | Vite proxy (`vite.config.ts`): `/api/projects` → `http://localhost:8001/projects` (prefix stripped) |
| Docker (nginx) | `nginx.conf`: `location /api/ { proxy_pass http://projects-service:8001/; }` (trailing slash strips the prefix) |

Because the browser always calls its own origin, there's no CORS in either mode.

## Environment

| Variable | Default | Purpose |
|---|---|---|
| `VITE_API_BASE` | `/api` | Base URL of the Projects Service API, read at **build** time (`.env.local` or the Docker build arg) |

Keep `/api` unless you really need to call the API directly, e.g. `http://localhost:8001`. In that case the Projects Service must allow the origin (`CORS_ORIGINS`) and expose `Content-Disposition`, otherwise the report file name isn't readable.

## Pages

| Route | Page |
|---|---|
| `/projects` | **Mes projets**: card grid with status, score `72/100` and verdict badges, and relative update time (« Mis à jour il y a 5 minutes »). The search box (debounced 300 ms) and the status filter live in the URL (`?q=…&status=DONE&page=2`), so Back/Forward and shared links work. 12 per page with « Précédent / Suivant ». Has loading-skeleton, empty, no-results and error-with-retry states. |
| `/projects/new` | `ProjectForm` (create) → on success, goes to the detail page with « Projet créé. » |
| `/projects/:id` | Detail: all fields, formatted budget, dates. « Modifier » / « Supprimer », both disabled while `ANALYZING`. Delete asks for confirmation in an accessible modal: focus starts on « Annuler », Tab stays inside, Esc closes, focus returns to the button. `#analysis` placeholder for BE-09. |
| `/projects/:id/edit` | Same `ProjectForm`, prefilled. While `ANALYZING`: warning notice and the form is disabled. |
| unknown project | « Projet introuvable » with a link back to the list |

### Analysis on the detail page (`components/analysis/`)

- **Launch:** « Lancer l’analyse » (DRAFT) or « Relancer l’analyse » (DONE/FAILED), with a spinner while the request runs. 409/502 errors are shown in French with « Réessayer ».
- **Live progress:** `hooks/useAnalysisPolling.ts`.
  - While the project is `ANALYZING`, it polls `GET /projects/{id}` + `GET /projects/{id}/analysis` every 3 s.
  - It stops on DONE/FAILED and on unmount, and pauses while the tab is hidden (an immediate refresh when it's visible again).
  - A failed poll shows « Connexion perdue, reconnexion… ». After 5 consecutive failures it shows « Suivi interrompu » with « Réessayer ».
  - Reloading the page during an analysis resumes polling.
- **Display:**
  - A status line (« Analyse en cours — 2/4 agents ont répondu »), a progress bar (`role="progressbar"`), and 4 agent cards: waiting / score + summary / error.
  - « Voir le détail » expands metrics (formatted units), findings sorted Élevé → Faible, recommendations (risk agent: « Risques identifiés » / « Mesures de réduction »), confidence and duration.
- **Synthesis:** an SVG score gauge (`role="img"` + `aria-label`), the verdict badge, the executive summary, « Risques clés », « Prochaines étapes », and a partial-analysis notice when agents are missing.
- **Report:**
  - « Télécharger le rapport (PDF) » saves the file under the server's name.
  - DONE without a report shows the `last_error` message (e.g. « Rapport non généré : service de rapports indisponible »).
  - FAILED shows `last_error` and offers « Relancer l’analyse ».
- Opening an already-analysed project loads its last analysis once; a 404 means none has run yet.
- `prefers-reduced-motion`: no card entrance, progress or gauge animation (spinners are slowed in `global.css`).
- The Projects Service's English error messages are translated in `api/client.ts` (`translateDetail`).

`ProjectForm` validates on the client with the same rules as the server (ARCHITECTURE §4, `components/projects/validation.ts`):
- Messages appear inline, field by field, after a field is first left (blur) or the form is submitted. A summary line counts the errors, and focus moves to the first invalid field.
- Server 422 errors are mapped onto the matching fields (`ApiError.fieldErrors`).
- Inputs carry `aria-invalid` and `aria-describedby` (error + help text), and the description and hypotheses have character counters.

## Structure

```
src/
  main.tsx, App.tsx      router: / → /projects, /projects, /projects/new, /projects/:id, /projects/:id/edit, * → 404
  styles/tokens.css      colours, radius, spacing scale, font stack
  styles/global.css      base styles, focus-visible outlines, .container / .page-header / .stack, responsive ≥ 375 px
  components/            Layout, Button + LinkButton, Badge, Card, Spinner, EmptyState, ErrorMessage, Notice,
                         FormField, ConfirmDialog (native <dialog>), Pagination (+ CSS)
  components/projects/   ProjectCard (+ skeleton), ProjectFilters, ProjectForm + validation.ts, ProjectInfo,
                         ProjectNotFound, projects.css
  components/analysis/   AnalysisSection, AgentCard + AgentDetails, SynthesisPanel, ScoreGauge, ReportDownload, analysis.css
  hooks/useProject.ts    load one project (loading / error / notFound / reload)
  hooks/useAnalysisPolling.ts  latest AnalysisView + 3 s polling while ANALYZING
  pages/                 ProjectsListPage, ProjectNewPage, ProjectDetailPage, ProjectEditPage, NotFoundPage
  api/types.ts           Project, ProjectCreate, ProjectList, AnalysisView, AgentResult, Synthesis, … (ARCHITECTURE §4/§5)
  api/client.ts          apiFetch / apiRequest, ApiError {status, detail}, 422 → readable French messages
  api/projects.ts        listProjects, getProject, createProject, updateProject, deleteProject,
                         startAnalysis, getAnalysis, downloadReport (Blob + file name from Content-Disposition)
  api/labels.ts          French labels (statuses, verdicts §6, agents, severities, metrics) + Intl fr-FR formatting
  utils/download.ts      saveBlob(blob, filename)
  utils/relativeTime.ts  formatRelative(iso) with Intl.RelativeTimeFormat('fr')
```

Usage:

```ts
import { listProjects, downloadReport } from './api/projects'
import { ApiError } from './api/client'
import { saveBlob } from './utils/download'

try {
  const { items, total } = await listProjects({ status: 'DONE', q: 'drone' })
  const { blob, filename } = await downloadReport(items[0].id)
  saveBlob(blob, filename)
} catch (e) {
  if (e instanceof ApiError) console.log(e.status, e.detail) // e.g. 422 "Titre : au moins 3 caractères"
}
```

Components: `<Badge kind="status" value="DONE" />`, `<Badge kind="verdict" value="GO_WITH_CONDITIONS" />`, `<Badge kind="severity" value="HIGH" />`, `<Button variant="primary|secondary|danger|ghost" loading>`, `<LinkButton to="/projects/new">`, `<Card title actions>`, `<Spinner block />`, `<EmptyState title message action />`, `<ErrorMessage error onRetry />`.

## Docker

```powershell
docker build -t agentverse-frontend frontend      # from C:\dev\agentverse
docker run -p 5173:80 agentverse-frontend          # needs a "projects-service" host on the same network (compose)
```

The build uses two stages: `node:20-alpine` runs `npm ci` and `npm run build`, then `nginx:alpine` serves `dist/`. nginx falls back to `index.html` for client-side routes, so a deep link like `/projects/<id>` survives a page reload.
