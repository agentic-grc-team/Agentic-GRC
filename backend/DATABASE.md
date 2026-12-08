# Database and identity model

This document covers the current organization identity model and the additive interview persistence slice. The attached project DDL remains the canonical target for assessment, evidence, and result normalization; those existing tables are migrated in later phases after reference-data mapping is approved.

## Identity and application data

Supabase Auth owns credentials, email verification, OAuth identities, and access/refresh tokens. The application does not store passwords or provider identity tokens. `public.users.id` is the same UUID as `auth.users.id`; the profile table stores the application email snapshot, platform-admin flag, deactivation state, and audit timestamps. The cross-schema foreign key cascades profile removal when an Auth identity is deleted.

The backend validates each bearer token through Supabase Auth's `/auth/v1/user` endpoint, then resolves or provisions the matching application profile. Roles and organization access are read from application tables, never trusted from user-editable token metadata.

## Tables

| Table | Purpose | Key relationship |
| --- | --- | --- |
| `auth.users` | Supabase-managed credentials and identities. | Supabase Auth owns this table; application migrations never create it. |
| `public.users` | Application profile and platform privileges. | `id` references `auth.users.id`. |
| `public.organizations` | Client organization name, sector, size, and duplicate-name audit. | Creator and duplicate confirmer reference `public.users`. |
| `public.organization_memberships` | User access and role within one organization. | Unique organization/user pair; roles are administrator, consultant, or representative. |
| `public.organization_invitations` | Pending invitations, hashed one-time token, role, expiry, and acceptance audit. | On acceptance, links the new or existing profile and creates membership. |
| `public.industry_sectors` | Sector lookup values used by organization profiles. | Referenced by organizations. |
| `public.organization_sizes` | Size lookup values used by organization profiles. | Referenced by organizations. |

Organization invitations expire after seven days. The raw invitation token is included only in the email; the database stores its SHA-256 hash. A new invitee's account is created through the Supabase Admin Auth API only after that token is validated. An existing Auth user signs in first and accepts the invitation through the authenticated organization API.

## Access boundaries

Row Level Security is enabled on the application tables. The frontend uses Supabase only for Auth and calls domain endpoints through FastAPI; it must never receive the Supabase secret key. No direct Data API policies are defined for these application tables. The FastAPI service uses the configured PostgreSQL connection for domain queries and enforces organization membership and role checks.

The first platform administrator must first be created and email-confirmed in Supabase Auth, then linked by the backend CLI. Do not seed an application-only user because every profile must reference an Auth identity.

## Migration notes

`20261006_0005_supabase_auth_identity` removes the former local password and OIDC columns, links profiles to `auth.users`, and enables RLS on the application's public tables. It stops before changing the schema if it finds an application profile without a matching Supabase Auth identity. If earlier migrations were already applied and `public.users` contains data, map those profiles to matching Auth UUIDs before running it; do not bypass the preflight check.

The migration is prepared but has not been applied to the remote Supabase project from this environment. Check the current Alembic revision and take a backup before applying schema changes.

## Interview persistence and checkpoint state

Migration `20261020_0008` adds the interview catalog/session slice: framework and knowledge-base version identifiers, interview blocks, modules and questions, participants, assessment sessions, session participants, interview turns, and normalized interview source links for decision traces. Tenant-owned session, turn, and trace-source rows use composite organization-scoped foreign keys. RLS is enabled on the new public tables; the FastAPI database role remains responsible for membership checks because no direct Supabase Data API policies are defined.

The existing `assessments` table still carries the earlier text fields for framework and knowledge-base versions. The new catalog is additive; a follow-up migration must map those existing values before replacing legacy columns or normalizing assessment controls. The optional `questions.statement_id` and `questions.remediation_template_id` references remain nullable until those catalog tables are brought in. For trace compatibility, interview sources are written both to the normalized `decision_trace_sources` rows and to the legacy trace JSON until the trace API is migrated.

LangGraph checkpoint state is stored separately in the non-exposed `agentic_grc_private` schema. Alembic creates that schema and revokes access from `PUBLIC`; the LangGraph library owns its checkpoint tables and migrations. After applying Alembic, initialize those tables once with:

```powershell
cd backend
python -m app.cli init-interview-checkpointer
```

Checkpoint threads use the assessment session UUID. Graph state must be JSON-compatible, use the restricted MsgPack serializer, and contain no credentials. Checkpoints are working memory, not the canonical record of answers or findings. They contain conversation state and are subject to the same production-data gate and future retention/deletion policy as interview turns.

The backend defaults `INTERVIEW_DATA_MODE` to `synthetic`. `approved_anonymized` requires `INTERVIEW_ANONYMIZED_DATA_APPROVED=true`. `real` fails settings validation unless transfer, retention, deletion, redaction, storage, and topology gates are each explicitly enabled. These switches record deployment approvals; they do not replace the required written approval in [ADR 0003](../docs/decisions/0003-interview-data-governance.md).

## Microsoft 365 configuration snapshots

`20261130_0014_tenant_configuration_snapshots` adds `public.tenant_configuration_snapshots` (AGRC-161). Each row is one dated read of an organization's Microsoft 365 tenant for one assessment: the composite foreign key keeps the assessment in the same organization, `collected_by_user_id` records the consultant, and `data` (JSONB) holds every collected section with its status (`collected`, or `not_available` when the tenant licence lacks the feature). Rows are only added after the whole read succeeds and are never edited; a new collection adds a new row. Decision traces cite them as `tenant_configuration:<snapshot_id>/<path>`.

The snapshot lists the tenant's users and administrators, so the API only shows it to administrators and consultants of the organization. `MS365_DATA_MODE` is `disabled` by default; `sample` reads bundled synthetic data, and `graph` reads the tenant of `MS365_ORGANIZATION_ID` with read-only application permissions.

`20261130_0015_tenant_check_results` adds `public.tenant_check_results` (AGRC-162): one row per identity check and snapshot, written in the same transaction as the snapshot. The checks are MFA required for all users (PR.AA-03), the number of Global Administrators (PR.AA-05) and accounts inactive for 90+ days (PR.AA-01). Each row stores the outcome (`pass`, `fail` or `not_available`), what was observed and its `tenant_configuration:` sources, and links to the assessment's control with that code when there is one. These rows are evidence only: they never write `control_results`.

`20261208_0024_mfa_registration_check` allows a fourth check, `mfa_registration` (PR.AA-03): enabled member accounts that have not registered an MFA method, from the MFA registration report (needs Entra ID P1).

## NIST CSF 2.0 Core catalog

`20261201_0019_framework_elements` adds `public.framework_elements` (AGRC-173): one row per NIST CSF 2.0 Core outcome (6 functions, 22 categories and 106 subcategories) under a framework version, with its code, level, parent code, name (functions and categories) and official description, in framework order. `(framework_version_id, code)` is unique. It is shared catalog data with no organization data, so it has no `organization_id`; RLS is enabled like on the other application tables.

The rows come from `app/data/nist_csf_2_0/core.csv`, extracted from NIST's CSF 2.0 Organizational Profile Template (source and hash in `SOURCE.md` next to it). Load them with `python -m app.cli import-csf`, which creates the `nist-csf` framework and its `2.0` version if needed and can be run again safely: unchanged rows stay, changed wording is updated and nothing is duplicated. The CSF 1.1 `PR.IP` rows and the `EX.*` extension rows of the third-party maturity workbook are not part of the catalog.

## Self-hosted PostgreSQL (Beta VM)

On a plain PostgreSQL, `auth.users` is only the stub from `tests/sql/supabase_auth_stub.sql`; it keeps
no passwords, and authentication stays in Supabase. Setup order:

1. Create the role and the database.
2. Run `tests/sql/supabase_auth_stub.sql` once (the only use of that file outside tests), then
   `deploy/vm/postgres/auth-users-grants.sql`.
3. `alembic upgrade head`.
4. Set `AUTH_MIRROR_LOCAL_IDENTITIES=true`. After Supabase verifies a user's token, the API writes a
   minimal `auth.users` row (id, email, confirmation time) in the same transaction as the profile.
   The mirror grants nothing: memberships, roles and `is_platform_admin` stay in `public.*`. If the
   flag is on against a database that has `auth.schema_migrations` (real Supabase), nothing is
   written and the API answers 503.
5. Sign in once as the future admin, then run `python -m app.cli bootstrap-admin`.
