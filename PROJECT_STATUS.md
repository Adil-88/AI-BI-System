# Project Status - Pulse

Final Year Project: an AI-enhanced BI system for an office supply SME,
branded as "Pulse", with an agentic AI chatbot (OpenAI API) and n8n
automation layered on top of real business data. This document is a
snapshot of what exists, what's known to be
missing or fragile, and what's left to build, so anyone (including future
you) can pick this up without re-deriving context from the commit history.

Stack: **React (Vite) + Tailwind CSS v4** frontend, **Flask + SQLAlchemy**
backend, **MySQL** database, **OpenAI API** for AI, **n8n** for automation
(not yet wired up).

---

## 1. CURRENT STATE

### 1.1 Database schema

11 tables, created via `backend/scripts/init_db.py` (`db.create_all()` -
additive only, doesn't drop/alter existing tables). All models live in
`backend/app/models/`.

**`users`** (`user.py`)
| field | type | notes |
|---|---|---|
| id | int PK | |
| name | string(150) | required |
| email | string(120) | required, unique |
| password_hash | string(255) | required - scrypt hash, never plaintext |
| role | enum `user_role` | `business_owner`, `sales_manager`, `inventory_manager`, `financial_analyst` |
| created_at | datetime | default now |

Relationships: has many `sales`, `expenses`, `stock_movements`, `activity_logs`.

**`categories`** (`category.py`): `id`, `name` (required), `description`.
Has many `products`.

**`suppliers`** (`supplier.py`): `id`, `name` (required), `contact_person`,
`email`, `phone`, `address`. Has many `products`.

**`products`** (`product.py`): `id`, `name` (required), `description`,
`category_id` (FK → categories, nullable), `supplier_id` (FK → suppliers,
nullable), `cost_price`, `selling_price` (both required numeric(10,2)),
`stock_quantity` (default 0), `reorder_level` (default 0), `created_at`.
Belongs to category/supplier; has many `sale_items`, `stock_movements`.

**`services`** (`service.py`): `id`, `name` (required), `description`,
`price` (required). Has many `sale_items`.

**`customers`** (`customer.py`): `id`, `name` (required), `type` (enum
`customer_type`: `walk_in`, `corporate`, required), `contact_person`,
`email`, `phone`, `address`, `created_at`. Has many `sales`.

**`sales`** (`sale.py`): `id`, `customer_id` (FK → customers, **nullable**
- walk-in with no record), `user_id` (FK → users, required - who recorded
it), `sale_date` (default now), `total_amount` (required), `payment_status`
(enum `payment_status`: `paid`, `unpaid`), `due_date` (date, nullable -
required by the API when unpaid), `channel` (enum `sale_channel`:
`in_store`, `online`). Belongs to customer/user; has many `sale_items`
(cascade delete-orphan).

**`sale_items`** (`sale_item.py`): `id`, `sale_id` (FK → sales, required),
`product_id` (FK → products, nullable), `service_id` (FK → services,
nullable), `quantity`, `unit_price`, `subtotal`. DB-level check constraint:
`product_id IS NOT NULL OR service_id IS NOT NULL`. The API additionally
enforces **exactly one** of the two (not both) - the DB constraint alone
would allow both to be set.

**`expenses`** (`expense.py`): `id`, `description` (required), `category`
(required, free-text string - not an FK to any lookup table), `amount`
(required, numeric), `expense_date` (datetime, required), `user_id` (FK →
users, required). Belongs to user.

**`stock_movements`** (`stock_movement.py`): `id`, `product_id` (FK →
products, required), `change_type` (enum `stock_change_type`: `restock`,
`sale`, `adjustment`), `quantity_change`, `previous_stock`, `new_stock`,
`timestamp`, `user_id` (FK → users, required - who caused the change).
Currently the **only** writer of this table is the sales flow (`change_type
= sale`, negative `quantity_change`) - nothing writes `restock` or
`adjustment` rows yet (no restock/adjustment endpoint exists).

**`activity_log`** (`activity_log.py`): `id`, `user_id` (FK → users,
nullable), `action` (required), `details` (text), `source` (enum
`activity_source`: `manual`, `ai`), `timestamp`. **⚠ Table and model exist
but nothing in the codebase writes to it yet** - no audit trail is
currently being recorded despite the schema supporting one. See §1.6.

### 1.2 API endpoints

All under `/api`, registered in `backend/app/__init__.py`. Base URL from
`backend/.env` (`http://localhost:5000` in dev) / `frontend/.env`
(`VITE_API_URL`).

**Health** (`routes/health.py`)
- `GET /api/health/` - liveness check, `{"status": "ok"}`

**Auth** (`routes/auth.py`) - see §1.3 for full detail
- `POST /api/auth/register` - create a user; hashes password, validates
  email format / role / password length (≥8 chars), rejects duplicate
  email (409)
- `POST /api/auth/login` - verify credentials, issue a JWT
- `GET /api/auth/me` - **protected**, returns the identity encoded in the
  caller's token (demonstrates the auth decorator; not otherwise used)

**Products / Services / Categories / Suppliers / Customers / Expenses** -
identical CRUD shape, one file each (`routes/products.py`, `services.py`,
`categories.py`, `suppliers.py`, `customers.py`, `expenses.py`):
- `GET /api/<resource>` - list all
- `GET /api/<resource>/<id>` - get one, 404 if missing
- `POST /api/<resource>` - create, validates required fields + types
  (numeric ranges, FK existence, enum membership, basic email format
  where relevant)
- `PUT /api/<resource>/<id>` - partial update, same validation rules
  applied only to fields actually sent
- `DELETE /api/<resource>/<id>` - delete, 404 if missing

Resource-specific validation worth knowing:
- **Products**: `category_id`/`supplier_id` (if given) must reference
  existing rows; `cost_price`/`selling_price` required & non-negative.
- **Customers**: `type` must be `walk_in` or `corporate`.
- **Expenses**: `expense_date` accepts either `YYYY-MM-DD` or full ISO
  datetime; `user_id` must exist; `amount` must be positive.
- **Suppliers/Customers**: `email`, if provided, must contain `@` (not a
  full RFC validation - deliberately basic).

**Sales** (`routes/sales.py`) - the one non-trivial endpoint:
- `POST /api/sales` - creates a multi-line transaction. Validates
  `user_id`/`customer_id` existence, `payment_status` ∈ {paid, unpaid},
  `channel` ∈ {in_store, online}, `due_date` required iff unpaid (rejected
  if present when paid), `items` non-empty list where each item has
  **exactly one** of `product_id`/`service_id` plus a positive `quantity`.
  **Stock check aggregates requested quantity per product across all line
  items first** (so two line items for the same product are checked
  against their combined demand, not independently), and **rejects the
  whole sale** if any product is short - this was explicitly tested,
  including the exact-stock-exhaustion boundary. On success: creates the
  `Sale` + one `SaleItem` per line (unit price snapshotted from the
  product/service's *current* price), decrements `stock_quantity`, and
  writes one `StockMovement` (`change_type=sale`) per product line item -
  all inside a single try/flush/commit block that rolls back on any
  exception.
- `GET /api/sales` - list all, each with nested line items (product/service
  names resolved, not just IDs) and customer/user names.
- `GET /api/sales/<id>` - single sale, same full detail. 404 if missing.
- **No `PUT`/`DELETE` for sales yet** - voiding or refunding a sale isn't
  supported at the API level.

**Chatbot** (`routes/chatbot.py`, `services/openai_service.py`)
- `POST /api/chatbot/message` - bare MVP passthrough: takes `{message}`,
  sends it to OpenAI (`gpt-4o-mini`) with a single hardcoded system prompt,
  returns the reply. **No function/tool calling, no access to business
  data, no RBAC, no conversation history, nothing written to
  `activity_log`.** This is a stub, not the agentic chatbot described in
  the project brief - see §2.2.

### 1.3 Auth / RBAC setup

- **Password hashing**: `werkzeug.security.generate_password_hash` /
  `check_password_hash` (scrypt). Verified no plaintext password is ever
  stored or returned in any response.
- **JWT**: `PyJWT`, HS256, signed with `SECRET_KEY` from `backend/.env`.
  Payload: `sub` (user id, as a string - PyJWT requires this), `role`,
  `iat`, `exp` (24h from issue). Generated/verified in
  `backend/app/utils/auth.py` (`generate_token`, `decode_token`).
- **Decorators** (`backend/app/utils/auth.py`):
  - `token_required` - validates the `Authorization: Bearer <token>`
    header, returns 401 if missing/invalid/expired, sets
    `flask.g.current_user = {"id": ..., "role": ...}` on success.
  - `roles_required(*roles)` - builds on `token_required`, additionally
    returns 403 if the caller's role isn't in the allowed set. Built and
    tested (register/login validation, token rejection paths, a role match
    vs. mismatch check) but **not yet applied to any route**.
- **⚠ Known gap**: every business CRUD route (products, services,
  categories, suppliers, customers, expenses, sales) is currently **open -
  no auth required at all**. Only `/api/auth/me` demonstrates
  `token_required`. This is intentional at this stage (auth was built
  before RBAC was applied - see §2.4) but must be closed before any real
  deployment.
- **SECRET_KEY**: originally the scaffold placeholder `change-me` (9
  bytes, flagged by PyJWT as insecure). Replaced with a 32-byte
  `secrets.token_hex(32)` value directly in `backend/.env`. This
  invalidates any previously issued tokens, which is fine since none were
  in real use.

### 1.4 Frontend pages / components

Stack: React 19 + Vite 8, `react-router-dom` v7 (`BrowserRouter`,
client-side only - no SSR/loaders/actions), Tailwind CSS v4, `lucide-react`
icons, `@fontsource-variable/inter` (self-hosted font, no CDN dependency),
`axios` for API calls.

**Routing** (`src/App.jsx`): `/login` is public. Everything else
(`/dashboard`, `/sales`, `/products`, `/services`, `/customers`,
`/suppliers`, `/expenses`, `/reports`, `/settings`) sits behind
`RequireAuth`, a layout-route guard (`src/components/auth/RequireAuth.jsx`)
that redirects unauthenticated visitors to `/login` and remembers the
originally requested path so login returns them there. `/` and unknown
paths redirect based on auth state.

**Auth state** (`src/context/AuthContext.jsx`): `{token, user}` persisted
to `localStorage` under key `ai-bi-auth`, rehydrated on load (survives
refresh). Sets axios's default `Authorization: Bearer <token>` header
whenever a token is present, so any future authenticated call just works.
Exposes `login(email, password)`, `logout()`, `user`, `isAuthenticated`.

**Pages** (`src/pages/`):
- `Login.jsx` - split-panel layout (dark navy brand panel / white form
  panel, 50/50 at desktop widths), calls `login()`, shows the API's error
  message inline on failure, redirects to the originally-requested page
  (or `/dashboard`) on success.
- `Dashboard.jsx` - backend connectivity badge (`GET /api/health/`) +
  welcome text using the logged-in user's name from context; otherwise a
  placeholder.
- `Sales.jsx`, `Products.jsx`, `Services.jsx`, `Customers.jsx`,
  `Suppliers.jsx`, `Expenses.jsx`, `Reports.jsx`, `Settings.jsx` - **all
  currently stubs**: `AppLayout` + a shared `ComingSoon` placeholder, no
  real tables/forms/data wired to the CRUD APIs yet. This is the bulk of
  §2.1's remaining work.

**Layout shell** (`src/components/layout/`):
- `Sidebar.jsx` - fixed dark-navy left column, `NavLink`-based nav (active
  state driven by the real route) to all 8 sections, shows the logged-in
  user's real name/role/initials, working logout button.
- `Header.jsx` - page title/subtitle (passed per-page), notification bell
  (visual only, not wired to anything real), user chip (visual only).
- `AppLayout.jsx` - composes Sidebar + Header around a scrollable content
  area (`flex h-screen` two-column layout, not literal `position: fixed`).

**Shared components**: `ComingSoon.jsx` (stub-page placeholder).

### 1.5 Design system

- **Colors** - custom Tailwind v4 theme tokens defined in `src/index.css`
  under `@theme` (CSS-first config, no `tailwind.config.js`):
  - `brand-50…950` - a hand-picked deep-navy scale for structural/brand
    surfaces (sidebar background `brand-950`, headings, primary buttons).
  - `accent-50…900` - a warm-amber scale, deliberately reserved for
    actions/highlights/active states only (active nav item, primary CTA
    buttons, notification dot) - not used as a general color.
  - Tailwind's built-in `slate` scale is used as-is for all neutral text /
    borders / backgrounds in the light content area (never redefined).
- **Font** - Inter (variable weight), self-hosted via
  `@fontsource-variable/inter/wght.css`, `--font-sans` set in `@theme`
  with a `ui-sans-serif, system-ui, ...` fallback stack. No external font
  CDN calls.
- **Layout concept** - two-column app shell: fixed 16rem dark sidebar +
  flexible header/content column, built with `flex h-screen` (not
  `position: fixed` - avoids the classic margin-offset compensation
  issues that pattern requires).
- **Key files**: `frontend/src/index.css` (all theme tokens),
  `frontend/vite.config.js` (`@tailwindcss/vite` plugin wiring),
  `frontend/src/components/layout/*` (Sidebar/Header/AppLayout).

### 1.6 Known issues / flagged items

Roughly in order of how much they'd matter before real use:

1. **RBAC not enforced anywhere yet.** All business CRUD routes are open
   with no auth check at all. The decorators exist and are tested; they
   just aren't applied. See §2.4 - this is explicitly next in the plan.
2. **`activity_log` table is dead schema.** Nothing writes to it - no
   audit trail exists despite the model being defined and imported. Needs
   a decision on *where* to log from (route-level hook? explicit calls in
   each mutating endpoint?) before it's useful.
3. **Chatbot is a stub**, not the agentic assistant described in the
   project brief - no function calling, no data access, no RBAC gating on
   AI-triggered actions. See §2.2.
4. **No automated test suite** beyond one trivial health-check test
   (`backend/tests/test_health.py`). Everything else has been verified
   manually/via scripted curl+Python during development, not via a
   repeatable test suite. Frontend has no test setup at all.
5. **CORS is wide open** (`flask-cors` default - allows all origins). Fine
   for local dev, must be restricted to the real frontend origin(s) before
   deployment.
6. **No rate limiting** on `/api/auth/login` or `/register` - currently
   brute-forceable.
7. **No pagination** on any list endpoint (`GET /api/products`, `/sales`,
   etc. return every row). Not a problem at current data volumes; will
   need addressing before real usage at scale.
8. **Sales can't be edited or voided** - `POST`/`GET` only, no `PUT`/
   `DELETE` on `/api/sales`.
9. **No restock/adjustment endpoint** - `stock_movements` can currently
   only get `sale`-type rows (written automatically by the sales flow).
   Manually restocking a product or making a stock adjustment isn't
   possible via the API yet, even though the schema supports it.
10. **A demo user exists in the live dev database**
    (`demo@example.com`, `business_owner` role, id 7 as of this writing -
    created for testing the login page end-to-end). Rotate or delete it
    before this database is used for anything real.
11. **Insufficient-stock handling on sales is implemented and verified**
    (aggregated per-product check across line items, whole-sale rejection,
    tested at the exact-exhaustion boundary) - flagging here only because
    it was explicitly called out as something to check; it is **not** an
    open issue.

---

## 2. REMAINING WORK (planned order)

### 2.1 Finish frontend pages
Replace the `ComingSoon` stubs with real functionality, wired to the
already-built CRUD APIs:
- **Dashboard** - real summary widgets (sales today/this month, low-stock
  count, outstanding unpaid sales, recent activity) instead of the current
  placeholder.
- **Sales** - line-item builder (product/service picker + quantity),
  calls `POST /api/sales`; list/detail views using the existing `GET`
  endpoints.
- **Products, Services, Customers, Suppliers, Expenses** - standard
  list + create/edit form + delete pattern against their respective CRUD
  endpoints. Categories doesn't have a dedicated nav item currently
  (deliberate - likely belongs nested under Products management) but the
  API exists if it's needed standalone.
- **Reports** - depends on what's needed once real data exists; likely
  sales-over-time, expense breakdown, stock-level views.

### 2.2 AI chatbot integration
- Replace the bare passthrough in `routes/chatbot.py` with OpenAI
  function/tool calling against the real business data (e.g. "what's low
  on stock", "record a sale", "what did we spend on X last month").
- Design the function schema carefully around what the AI is *allowed* to
  do - this is where RBAC enforcement on AI-triggered actions matters:
  an AI acting on behalf of a `sales_manager` shouldn't be able to invoke
  functions that manipulate expenses, for instance.
- Log AI-initiated actions to `activity_log` with `source=ai`.
- Needs conversation/session handling (currently stateless, one message
  in, one reply out, no history).

### 2.3 n8n automation workflows
- Low-stock alerts (using `reorder_level` vs `stock_quantity` on
  products - the field already exists, nothing currently reads it
  proactively).
- Scheduled reports (e.g. weekly sales/expense summary).
- Reorder triggers, once there's a restock/adjustment endpoint to call
  into (see §1.6 item 9 - likely needs building alongside this).
- `N8N_WEBHOOK_URL` is already a defined (empty) config value in
  `backend/.env` / `config.py`, unused so far.

### 2.4 RBAC enforcement across existing routes
The mechanism (`roles_required`) is built and tested - this is "just"
applying it, but requires deciding the actual permission matrix first:
which of the 4 roles (`business_owner`, `sales_manager`,
`inventory_manager`, `financial_analyst`) can do what, on which resources.
Likely needs a short design pass before writing the decorator calls, since
getting this wrong (over- or under-restrictive) is more annoying to
unwind later than to get right up front.

### 2.5 Testing, bug fixing, polish
- Build out `backend/tests/` beyond the one health-check test - unit/
  integration tests for the CRUD endpoints and especially the sales
  transaction logic (stock aggregation, rollback-on-failure).
- Frontend test setup (currently none).
- General UI polish once real pages replace the stubs.

### 2.6 Deployment
- **Railway first** - straightforward for a Flask + MySQL + static
  frontend setup, good default for getting a working deployment fast.
- **AWS (Elastic Beanstalk) later, as a bonus if time permits** - would
  mean re-doing the deployment story (EB for the backend, RDS for MySQL,
  Amplify for the frontend), not a migration of the Railway setup.

---

## 3. FUTURE ENHANCEMENTS (not required - only if time permits after core system is complete)

- **Customer-facing catalog/order-request page** - no login, no AI, no
  real payment processing; just browse products/services and submit a
  pending order for staff to action. Would need a new, deliberately
  minimal public endpoint (or a read-only subset of the existing
  products/services data) plus a way to land submitted requests somewhere
  staff can see them (a new `pending_orders`-style table, or possibly
  reusing `sales` with a new status) - not designed yet, listed here only
  as a candidate.
- **AWS migration with Elastic Beanstalk, RDS, Amplify**, plus SES /
  Secrets Manager / CloudWatch as polish on top of that - see §2.6.
- **Multi-tenant architecture** (`company_id` isolation on every table,
  a platform-admin layer above individual businesses) - **explicitly out
  of scope for this FYP.** The actual design target is a single-tenant,
  deployable product (one business per deployment). Noted here only so
  it isn't mistaken for an oversight if it comes up later - it's a
  deliberate boundary, not a gap.
