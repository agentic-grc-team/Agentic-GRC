# Security and technical debt maintenance (AGRC-257)

## Dependency checks

Run the following from `frontend/` with the supported Node version:

```powershell
npm ci
npm audit --omit=dev
npm audit
npm ls cross-spawn
```

GHSA-ghv9-86vm-4v8m affects the development-only `cross-spawn` dependency previously
resolved to 7.0.6. Review `npm audit fix --dry-run` and use
`npm audit fix --package-lock-only --ignore-scripts` if the dry run shows only the intended
compatible update. Review the lockfile diff, then run `npm ci` and repeat both audits.
Do not use `--force` or manually edit integrity hashes. See
<https://github.com/advisories/GHSA-ghv9-86vm-4v8m>.

Audit backend requirements using an isolated tool environment, not the application venv:

```powershell
python -m venv "$env:LOCALAPPDATA\agrc-security-audit-venv"
$auditPython = "$env:LOCALAPPDATA\agrc-security-audit-venv\Scripts\python.exe"
& $auditPython -m pip install pip-audit==2.10.1
& $auditPython -m pip_audit --strict -r backend/requirements.txt
```

Run from the repository root. The audit resolves the declared requirements at the time
of the scan; it does not prove that an older deployed environment uses those versions.
Audit the actual deployment environment separately with its operator. Record each finding,
affected version, remediation or reason for deferral, and verification outcome. Avoid blanket
upgrades or suppressing warnings merely to obtain a green check.

### Initial audit baseline (2026-12-02)

| Dependency | Observed version | Advisory | Remediation |
| --- | --- | --- | --- |
| cross-spawn (ESLint development dependency) | 7.0.6 | GHSA-ghv9-86vm-4v8m | Lockfile updated to 7.1.2; both npm audits reported zero vulnerabilities after a clean install. |
| pytest (test tooling) | 8.0.0 | PYSEC-2026-1845 | Pin 9.0.3 and rerun the audit and full regression suite. |
| pdfminer.six (PDF extraction) | 20231228 | PYSEC-2026-1761, PYSEC-2026-1762 | Upgrade pdfplumber to 0.11.10, which pins pdfminer.six 20260107; rerun audit and PDF evidence extraction tests. |

The Python audit printed each advisory twice (six rows, three unique identifiers).
A repeat requirements audit reported no known vulnerabilities, and the full backend
regression passed after installing the updated versions in a fresh venv. No advisory is ignored. See the [pdfplumber release notes](https://github.com/jsvine/pdfplumber/releases/tag/v0.11.10).
The tracked environment-file check found only backend and frontend example templates;
this is not a scan of the full Git history. No occurrences of the three searched deprecated
Python/Starlette expressions were found in tracked backend source.

The separate Dependency security audit workflow runs on dependency changes, weekly, and
on demand. It reports nonzero audit exits as failures; existing required CI check names are
unchanged. Do not mark the audit as a required merge gate until the team reviews the baseline.
The existing CI uses read-only repository permissions and does not persist checkout credentials.

## Secrets and deployment review

- Check tracked environment files: `git ls-files -- ':(glob)**/.env*'`. Only sanitized example
  files should be tracked. Ignore rules do not remove previously tracked files or history.
- Use an approved secret scanner (e.g. Gitleaks with redacted output) on the repository and its
  history. Do not paste secret values into issues or chat. Rotate exposed credentials and follow
  the team's incident process; deleting a file alone does not revoke credentials.
- Review repository secret scanning/push protection availability with the owner. Treat edits to
  scanner workflows and fingerprint exceptions as security-sensitive review changes.

### Git history scan baseline (2026-12-02)

Gitleaks v8.24.2 scanned 287 locally available commits (all local refs, including feature
branches). Four `generic-api-key` findings were checked against their original commits:

| File | Classification |
| --- | --- |
| `backend/app/services/report_signing.py` | Python type annotation, no key value |
| `deploy/vm/backend.env.example` | Empty Microsoft 365 secret placeholder |
| `backend/.env.example` | Empty Microsoft 365 secret placeholder |
| `frontend/playwright.config.js` | Synthetic local E2E publishable key |

The four historical fingerprints in `.gitleaksignore` are narrow, reviewed exceptions.
Repeating the scan with those exceptions reported no leaks. This is not proof that no
secrets exist outside the scanned refs or that the scanner detects every possible secret.
Following PR #113 review, the Secret scanning workflow uses separate scan scopes:

- Pull requests: the immutable event base SHA through checked-out HEAD (`base..HEAD`),
  excluding unrelated branch history. A missing base fails the check.
- Pushes to main: all history reachable from HEAD, including newly reachable commits.
- Weekly and manual runs: all fetched refs and HEAD (`--all HEAD`).

Every scan keeps redacted output, a read-only repository mount, a digest-pinned scanner,
no container network and the existing check name. No secret reports are uploaded.
The four existing fingerprint exceptions remain unchanged. A rebase or squash can change
an exception's commit SHA: review any new finding at its new commit, confirm it is a false
positive, and only then add a new narrow fingerprint. Never blindly copy an exception to
another commit, globally exclude a rule or file, or suppress a real credential. A stable
content-and-path allowlist may be considered separately after validating its exact scope.

### Deployment checks
- Verify actual deployed API responses carry `Cache-Control: no-store`,
  `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` and
  `X-Frame-Options: DENY`. Verify effective headers with the deployment owner: nginx may
  append `SAMEORIGIN` instead of replacing `DENY`. `Referrer-Policy` primarily governs
  document navigation and has limited effect on JSON responses. Unhandled exceptions may
  bypass the API middleware, so generic 500 responses are not guaranteed to include its
  headers; check error responses separately at the reverse proxy. Check HSTS and CSP at the actual
  HTTPS termination point, not blindly on the HTTP-only internal VM. Keep the same-origin
  Vite/reverse proxy architecture; do not enable unrestricted CORS to fix local preflights.
- Confirm app DB role grants, auth, RLS and tenant isolation separately with AGRC-239/241 and
  deployment verification under AGRC-196. Do not change production credentials, migrations or
  infrastructure as part of local QA.

## Repeatable local QA (plain PostgreSQL + real Supabase Auth)

Requires an existing local PostgreSQL Docker container with port 5432 published only on
`127.0.0.1:15432`, the local `postgres` password, a supported backend venv with requirements
installed, and existing authorized test Supabase accounts. Copy local environment configuration
from a trusted worktree, not example placeholder values. Do not share secrets.

From `backend/` using the backend venv's Python:

```powershell
python scripts/local_qa.py --database agrc_qa_feature_257 --serve
```

The script requires an isolated `agrc_qa_` database name. It checks the TCP endpoint against
Docker's PostgreSQL system identifier, asks for the local password without echo, overrides all
DB settings for child processes, verifies the effective application target, installs the auth stub,
applies migrations and initializes the LangGraph checkpointer. It never drops or stamps an
existing database. `--reuse` is an explicit option for a previously prepared local QA database.
If the target has a real Supabase Auth marker, the script refuses to proceed. It uses a local
superuser only for this development workflow; never use it for deployed environments.

The script does not create Supabase accounts, send invitations, modify remote identity data,
or assign administrator privileges. For an existing confirmed test account, sign in once and
use the documented `bootstrap-admin` CLI against the verified local QA DB. See
[Database and identity model](../../backend/DATABASE.md). Keep synthetic data only; do not
send real invitations or use real customer evidence. Auth itself still uses the configured
Supabase service. Use a dedicated test project if available.

In another PowerShell, from `frontend/`:

```powershell
$env:VITE_API_BASE_URL = "/api/v1"
$env:VITE_API_PROXY_TARGET = "http://127.0.0.1:8000"
$env:VITE_BASE_PATH = "/"
npm run dev -- --host 127.0.0.1 --port 4181
```

Open `http://localhost:4181`. Relative API URLs preserve Vite's same-origin proxy. The
script's child environment is isolated; it does not change the original `.env` or other worktrees.

For Windows pytest temp-directory permission failures, use a unique writable directory.
Before running pytest, explicitly configure and verify an isolated disposable local database;
never run integration or committing DB tests against a deployed database:

```powershell
$testTemp = Join-Path $env:LOCALAPPDATA ("AGRC-pytest-" + [guid]::NewGuid().ToString())
python -m pytest --basetemp="$testTemp"
```

For PowerShell file edits always read using `-Encoding UTF8` and write UTF-8 without BOM,
using LF endings (`Path.write_text(..., encoding="utf-8", newline="\n")` in Python).
Do not globally change Git configuration or run repository-wide
`git add --renormalize .`. Check `git ls-files --eol` and normalize only intended changed files.
Existing Git CRLF-to-LF notices are informational; ensure Prettier and `.gitattributes` agree.

## Regression checklist

- Frontend: npm audit (all and production), npm test, lint, changed-file formatting, build.
- Backend: pip audit, pip check, Ruff, full pytest with coverage on an isolated compatible DB.
- Run XLSX parsing/writing regression tests with warnings visible after the openpyxl update.
- Run the PDF download test with the explicit DOM click mock; do not globally hide jsdom errors.
- Check deprecated Starlette HTTP 413 constants in current code, including newly merged branches.
- Verify any Vite chunk-size warning is actually present before changing bundling; the last
  AGRC-226 build was below the configured warning threshold.
- Check GitHub Actions runs and runtime warnings after action upgrades. Existing job names and
  application Python/Node versions are preserved. Review action SHA pinning as a follow-up.
- Verify header tests and review actual deployed headers with the deployment owner.
- Keep any remaining warnings and unverified findings explicit in the PR and QA evidence.

## Local validation evidence (2026-12-02)

- Windows Python 3.12.10: 913 backend tests passed, including the seven new tests;
  coverage 91.97% (required 85%). No warnings summary was emitted.
- Fresh backend venv: pip check passed; resolved pytest 9.0.3, pdfplumber 0.11.10,
  pdfminer.six 20260107 and openpyxl 3.1.5. Requirements audit: no known vulnerabilities.
- Frontend: 355 tests across 33 files passed; lint, changed-file formatting and build passed.
  Both npm audits reported zero vulnerabilities. The jsdom navigation warning was absent.
- Local QA bootstrap created a fresh `agrc_qa_feature_257` database; all 15 migrations
  reached `20261130_0015` and the LangGraph checkpoint schema was initialized.
  Alembic check found no new upgrade operations.
- Targeted LF normalization and git diff check passed; no broad repository renormalization.
- Git history scan: four reviewed false positives; zero remaining findings on the scanned refs.

These results describe the locally tested branch before final integration. Linux CI, the new
secret scanning workflow, deployed dependency versions and post-deployment API/proxy headers
must still be verified. Do not interpret the local audit as production security certification.

## Deployment security baseline (2026-12-02)

Both the university frontend and API health endpoint returned HTTP 200 over HTTPS.

Observed reverse-proxy protections:
- HSTS with a one-year max-age.
- X-Frame-Options: SAMEORIGIN.
- X-Content-Type-Options: nosniff.
- Cache-Control: no-store and no-cache.
- Permissions Policy disables geolocation, microphone and camera.
- Explicit university origin in Access-Control-Allow-Origin.

Remaining considerations:
- CSP permits unsafe-inline and unsafe-eval.
- Referrer Policy could be more restrictive.
- Cross-origin rejection and preflight behavior were not tested.
- Verify effective API headers after redeployment.
- Coordinate reverse-proxy policy changes with the deployment owner.

Track deployment-specific verification under AGRC-196. This baseline is intended for the
private team repository; review and move sensitive deployment observations to a restricted
issue or document before making the repository public.
