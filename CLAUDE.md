# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Factory Inventory Management System Demo with GitHub integration - Full-stack application with Vue 3 frontend, Python FastAPI backend, and in-memory mock data (no database). Per-directory guidance lives in `client/CLAUDE.md` (Vue patterns) and `server/CLAUDE.md` (FastAPI patterns) — read those before deep work in either half.

> ⚠️ **This repository and any fork you create are PUBLIC.** Do not commit credentials, internal hostnames, or private registry URLs. `client/.npmrc` pins the public npm registry and `client/package-lock.json` is gitignored to prevent locally-configured registries from leaking into commits — leave both in place.

## Critical Tool Usage Rules

### Subagents
Use the Task tool with these specialized subagents for appropriate tasks:

- **vue-expert**: Use for Vue 3 frontend features, UI components, styling, and client-side functionality
  - Examples: Creating components, fixing reactivity issues, performance optimization, complex state management
  - **MANDATORY RULE: ANY time you need to create or significantly modify a .vue file, you MUST delegate to vue-expert**
- **code-reviewer**: Use after writing significant code to review quality and best practices
- **Explore**: Use for understanding codebase structure, searching for patterns, or answering questions about how components work
- **general-purpose**: Use for complex multi-step tasks or when other agents don't fit

### Skills
- **backend-api-test** skill: Use when writing or modifying tests in `tests/backend` directory with pytest and FastAPI TestClient

### MCP Tools
- **ALWAYS use GitHub MCP tools** (`mcp__github__*`) for ALL GitHub operations
  - Exception: Local branches only - use `git checkout -b` instead of `mcp__github__create_branch`
- **ALWAYS use Playwright MCP tools** (`mcp__playwright__*`) for browser testing
  - Test against: `http://localhost:3000` (frontend), `http://localhost:8001` (API)

## Stack
- **Frontend**: Vue 3 + Composition API + Vite (port 3000)
- **Backend**: Python FastAPI (port 8001)
- **Data**: JSON files in `server/data/` loaded via `server/mock_data.py`

## Quick Start

```bash
# Both servers at once (macOS/Linux)
./scripts/start.sh          # backend :8001, frontend :3000; logs in /tmp/inventory-*.log
./scripts/stop.sh           # stops both, frees the ports

# Backend only
cd server && uv run python main.py     # serves :8001, docs at /docs

# Frontend only
cd client && npm install && npm run dev # serves :3000
```

Data is loaded from `server/data/*.json` into memory at startup — edits to JSON require a server restart, and runtime writes never persist.

## Testing

Backend tests use pytest + FastAPI `TestClient` (the `client` fixture in `tests/backend/conftest.py` imports `app` from `server/main.py` directly — no running server needed).

```bash
cd tests
uv run pytest -v                                   # all backend tests
uv run pytest backend/test_inventory.py -v         # one file
uv run pytest backend/test_orders.py::test_name -v # one test
```

## Key Patterns

**Filter System**: 4 filters (Time Period, Warehouse, Category, Order Status) apply to all data via query params
**Data Flow**: Vue filters → `client/src/api.js` → FastAPI → In-memory filtering → Pydantic validation → Computed properties
**Reactivity**: Raw data in refs (`allOrders`, `inventoryItems`), derived data in computed properties

**Filter state is a global singleton**: `client/src/composables/useFilters.js` holds `selected{Period,Location,Category,Status}` at module scope — shared across all views. `getCurrentFilters()` renames them for the API: `Location → warehouse`, `Period → month`. The `month` param accepts a `YYYY-MM` string OR a quarter key (`Q1-2025`…`Q4-2025`, mapped in `main.py`'s `QUARTER_MAP`).

**i18n & auth**: `useI18n.js` + `locales/{en,ja}.js` drive UI translations (toggled via `LanguageSwitcher`); `useAuth.js` is a mock-auth composable feeding the profile menus. Both are client-only composables — no backend involvement.

## API Endpoints

Backend routes (all in `server/main.py`; filters are optional query params, `all`/absent = no filter):
- `GET /api/inventory` (`/{id}`) — warehouse, category
- `GET /api/orders` (`/{id}`) — warehouse, category, status, month
- `GET /api/dashboard/summary` — all four filters
- `GET /api/demand`, `/api/backlog` — no filters
- `GET /api/spending/{summary,monthly,categories,transactions}` — no filters
- `GET /api/reports/{quarterly,monthly-trends}` — computed on the fly from `orders`, no filters
- `GET /api/restocking/recommendations` — restock candidates derived from the demand forecast (`recommended_qty` = demand gap, `estimated_cost`); no filters
- `POST /api/orders` — submit a restocking order. Body is `{items:[{sku,quantity}]}` only; **price and max quantity are resolved server-side from `demand_forecasts` by SKU** (client prices/quantities are never trusted). Appends a `status:"Submitted"` order to the in-memory list (14-day lead time); shows in the Orders tab's Submitted Orders section

⚠️ **Frontend/backend drift on the `new_features` branch**: `client/src/api.js` calls `/api/tasks` (GET/POST/DELETE/PATCH, used by `TasksModal.vue`) and `/api/purchase-orders` (POST + GET by backlog item, used by the backlog modals). **Neither exists in `main.py` yet** — those endpoints must be added server-side (with Pydantic models) for those features to work.

## Common Issues
1. Use unique keys in v-for (not `index`) - use `sku`, `month`, etc.
2. Validate dates before `.getMonth()` calls
3. Update Pydantic models when changing JSON data structure
4. Inventory filters don't support month (no time dimension)
5. Revenue goals: $800K/month single, $9.6M YTD all months

## File Locations
- Views (routed pages): `client/src/views/*.vue` — routes defined in `client/src/main.js`
- Reusable UI + modals: `client/src/components/*.vue`
- Shared logic: `client/src/composables/` (`useFilters`, `useAuth`, `useI18n`), locales in `client/src/locales/`
- API Client: `client/src/api.js` — **base URL `http://localhost:8001/api` is hardcoded** (no Vite proxy); update here if ports change
- Backend: `server/main.py` (routes + Pydantic models), `server/mock_data.py` (JSON loader)
- Data: `server/data/*.json`; regenerate with `server/generate_data.py`
- Styles: `client/src/App.vue`

## Design System
- Colors: Slate/gray (#0f172a, #64748b, #e2e8f0)
- Status: green/blue/yellow/red
- Charts: Custom SVG, CSS Grid for layouts
- No emojis in UI
