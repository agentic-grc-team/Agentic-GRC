# Agentic GRC frontend

React + Vite interface for the first organization, account-login, and invitation workflows. The assessment conversation and AI analysis are intentionally out of scope.

## Run locally (PowerShell)

```powershell
cd frontend
npm install
Copy-Item .env.example .env
# Set the Supabase URL and publishable key in .env.
npm run dev
```

Open `http://127.0.0.1:4178`. Vite proxies `/api` requests to `http://127.0.0.1:8000` by default; set `VITE_API_PROXY_TARGET` if FastAPI runs elsewhere. `VITE_API_BASE_URL` can override the browser API base path.

## Authentication configuration

Set `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` from the Supabase project. Only the publishable/legacy anon key belongs in this frontend configuration. Never put `SUPABASE_SECRET_KEY`, a service-role key, database credentials, or an SMTP password in a `VITE_*` variable.

In Supabase Auth, disable public sign-ups so invited accounts are provisioned by the backend only. In URL Configuration, allow `http://127.0.0.1:4178/auth/callback` for local Google OAuth. Configure the Google provider in Supabase if the Google sign-in button should be active. Email/password remains available through Supabase Auth.

The app stores Supabase sessions in the current browser tab and sends the access token to FastAPI. FastAPI validates that token with Supabase before returning the platform profile. Google OAuth uses Supabase as the identity provider; use the same verified email that was invited. Organization membership and authorization remain in the application database.

## Deploying under a sub-path

By default the app is built for the root of a domain (`/`), which is what local dev and CI use. To serve it under a sub-path behind a reverse proxy, set `VITE_BASE_PATH` at build time:

```bash
VITE_BASE_PATH=/agentic-grc/ npm run build
```

- Asset URLs, client-side routes, the Google OAuth `redirectTo`, the avatar images and the default API base (`/agentic-grc/api/v1`) all follow the base path. Leave `VITE_API_BASE_URL` unset unless the API lives elsewhere.
- If the proxy strips the prefix (as the university proxy does), serve `dist/` at `/` and fall back to `index.html` for unknown paths. See `docs/deployment-vm.md`.
- Allow `https://<host>/<base>/auth/callback` in Supabase Auth URL Configuration.

## First setup

1. Configure the PostgreSQL, Supabase Auth, and SMTP settings in `backend/.env` and the public Supabase values in `frontend/.env`.
2. Configure Email in Supabase Auth. To enable Google, set up its OAuth client in Supabase and allow the local callback URL.
3. Apply the backend migrations and provision the initial administrator profile from an existing confirmed Supabase Auth user. See `backend/README.md` for the exact command.
4. Start FastAPI, then Vite. Sign in, create an organization, and invite a consultant or representative by email.
5. New invitees open the one-use email link and set a password. Existing accounts sign in and accept pending invitations from the workspace.

## Current scope

- Supabase email/password authentication and optional Google OAuth, with short-lived access tokens and SDK-managed refresh.
- Organization creation uses server-provided sector and size catalogs; fallback values are temporary until client-approved catalogs are supplied.
- Duplicate organization names require explicit confirmation.
- Administrators invite consultants or representatives. The backend sends a one-use link that expires after seven days through the configured SMTP server.
- Organization data is scoped through application memberships and FastAPI authorization. Assessment and AI analysis workflows are not part of this screen yet.
- Evidence uploads require active organization membership, including for platform administrators. The evidence page requests `GET /organizations?active_memberships_only=true` and preserves an eligible workspace through `/evidence?organization_id=<id>`.
- Opening evidence without workspace context requires selecting an organization before uploading. The target organization is displayed beside the upload area; switching organizations clears previous results and cancels the previous client request. Canceling a client request does not undo an upload already processed by the server.

Run frontend checks with `npm run lint`, `npm run format:check`, `npm test`, and `npm run build`. The formatting check covers changed frontend files relative to `origin/main` locally, or the PR base/previous commit in CI. To format a file before committing, run `npm run format -- src/path/to/file.jsx`. Existing files are formatted when they are edited; the check does not require a one-time reformat of the entire frontend. See [coding standards](../docs/coding-standards.md).

## Browser E2E tests

Install Chromium and run the browser suite with the following PowerShell commands:

```powershell
$env:PLAYWRIGHT_BROWSERS_PATH = "0"
npx playwright install chromium
npm run test:e2e
```

`npm run test:e2e:ui` opens Playwright's test runner interface. Set the same
`PLAYWRIGHT_BROWSERS_PATH=0` environment variable in other shells before installing
the browser and running tests.

The E2E suite exercises sign-in, organization creation and invitations, assessment
scope, evidence upload and attachment to a control, expert review, and report download
in Chromium. It uses a deterministic Supabase Auth and API stub in the browser; it does
not contact a real Supabase project, PostgreSQL database, SMTP server, or language model.
Backend API and PostgreSQL integration remain covered by the backend pytest suite. The
browser suite does not drive the AI interview: it seeds a deterministic interview result
after assessment creation so review and reporting can be exercised. The API-level
interview flow is covered by `backend/tests/test_interviews_e2e.py` and
`backend/tests/test_interviews_csf_e2e.py`.
