# Technical handover (AGRC-287)

This is the entry point for a team that takes over Agentic GRC. It says what runs where, what the
system depends on, how to install, update, back up and recover it, what to maintain, and which
limits are known. The details stay in the documents it links to; this page does not repeat them.

| | |
|---|---|
| Release | `v0.3.0` (final presentation, 16 Dec 2026). Baseline for final QA: `v0.3.0-rc.1` |
| Public URL | `https://gita.udea.edu.co/agentic-grc/` |
| Repository | `https://github.com/agentic-grc-team/Agentic-GRC` (`main` is protected: one approval and green CI) |
| Database schema | One Alembic head: `20261212_0025` |
| Data | Synthetic data only. No real client data has been processed |

> **Secrets stay out of the repository and out of this page.** Ask the team lead or Aligo for access,
> as described in [section 9](#9-access-to-hand-over). Never paste keys, passwords, tokens or `.env`
> content into an issue, a pull request, a chat or a commit.

## 1. Documentation map

| Need | Document |
|---|---|
| What the system is and how it is built | [`architecture.md`](architecture.md) |
| Why it is built that way | [`decisions/`](decisions/): framework scope (0001), agent and data policy (0002), interview data governance (0003), hosted model for synthetic data (0005) |
| First installation on the VMs | [`deployment-vm.md`](deployment-vm.md) |
| Day-to-day operations, troubleshooting, backup and recovery | [`runbook-vm.md`](runbook-vm.md) |
| Local development and the local model | [`../README.md`](../README.md), [`ollama-setup.md`](ollama-setup.md), [`coding-standards.md`](coding-standards.md) |
| Database schema and migrations | [`../backend/DATABASE.md`](../backend/DATABASE.md) |
| Knowledge base (22 subcategories, 35 questions) | [`knowledge-base/`](knowledge-base/) |
| Report signatures | [`report-signing.md`](report-signing.md), [`report-certificate-signing.md`](report-certificate-signing.md) |
| Exports | [`cynomi-json-export.md`](cynomi-json-export.md) |
| Microsoft 365 evidence | [`m365-tenant-setup.md`](m365-tenant-setup.md) |
| Tests, evaluations and their limits | [`testing/`](testing/) |

## 2. Infrastructure

| Component | Requirement on the Beta |
|---|---|
| App VM `agentic-grc` | Linux with systemd; NVIDIA Tesla M10 for the local model; nginx, the FastAPI backend (one uvicorn process) and Ollama |
| Database VM `db-agentic-grc` | PostgreSQL 18 (CI tests on PostgreSQL 16) with SSL and `scram-sha-256` |
| Backend runtime | Python 3.13, installed with `uv` (the VM's system Python is newer and is not used) |
| Frontend build | Node.js 22 (as in CI); the build output is static files served by nginx |
| Network | VMs reached only through the bastion `pai.udea.edu.co:22666`; the university reverse proxy ends TLS and forwards to nginx on port 80; it must allow responses of at least 120 s |

The VMs belong to the GITA group of the Universidad de Antioquia. Anything outside the VMs (the
proxy, DNS, the bastion, the SMTP relay) is managed by GITA.

## 3. External dependencies

| System | Used for | Needed for an assessment? | Notes |
|---|---|---|---|
| Supabase Auth | Sign-in, email confirmation, password reset | Yes | Reached through the nginx `/supabase/` proxy because of the university's Content-Security-Policy. Its Redirect URLs must include the public `/auth/callback` |
| Ollama with `llama3.1:8b` | Default interview model, on the app VM | Yes, unless Gemini is selected | Must run on the GPU; on the CPU most turns time out |
| Google Gemini (`gemini-3.5-flash`) | Optional interview model | No | Synthetic data only (ADR 0005). The backend refuses to start with it unless the synthetic-data and transfer-approval settings are set. The key belongs to Aligo |
| Microsoft Graph | Optional Microsoft 365 configuration evidence | No | Read-only permissions on Aligo's test tenant; client secret with an expiry date |
| GITA SMTP relay `smtp.gita.lan:25` | Invitation emails | No | Approved for invitations only. Without it, members can be added with SQL |
| GitHub Actions | CI: tests, lint, coverage gate, build, secret scan and dependency audits | For development | |

## 4. Configuration

- **Backend:** one file, `/etc/agentic-grc/backend.env` (`root:agrc`, mode `640`). Every variable,
  with its Beta value or a placeholder, is in
  [`deploy/vm/backend.env.example`](../deploy/vm/backend.env.example). The API reads it only at
  startup, so restart `agentic-grc-api` after a change.
- **Frontend:** the `VITE_*` settings are compiled into `frontend/dist`. Changing them means a
  rebuild (step 7 of [`deployment-vm.md`](deployment-vm.md)).
- **Optional settings:**
  - Gemini: `AGRC_LLM_PROVIDER`, `AGRC_GEMINI_MODEL` and `GEMINI_API_KEY`, with the approvals
    described in the example file.
  - Certificate signing of reports: `REPORT_CERTIFICATE_SIGNING_REQUIRED`,
    `REPORT_CERTIFICATE_PATH` and `REPORT_CERTIFICATE_PASSWORD`
    ([`report-certificate-signing.md`](report-certificate-signing.md)). Off on the Beta. When it
    is on and the certificate is missing or wrong, signing is refused rather than done without it.
  - Microsoft 365: the `MS365_*` values ([`m365-tenant-setup.md`](m365-tenant-setup.md)).
- After a merge that adds variables to the example file, compare it with the installed file (the
  `diff` command at the end of "Redeploying after a merge to main" in
  [`deployment-vm.md`](deployment-vm.md)).

## 5. Installing and updating

- **New installation:** [`deployment-vm.md`](deployment-vm.md), section 1 for the database VM,
  section 2 for the app VM, section 3 for the checks.
- **Update to a new release** ("Redeploying after a merge to main" in the same guide). For a
  release, keep this order:
  1. Take a database dump first (runbook section 8, "Restore the database from a backup", first
     command).
  2. Check out the release tag as `agrc`, install the backend requirements with `uv`, and run
     `alembic upgrade head`. `alembic heads` must print one head.
  3. Run `import-csf` (safe to repeat), rebuild the frontend and restart `agentic-grc-api`.
  4. Apply any change under `deploy/vm/` by hand: the installed nginx site and systemd units are
     copies.
  5. Run the checks (runbook section 4) and sign in through the public URL.
  6. Reports signed before a release that changes the rules or the report content show as
     outdated. Sign the demo reports again.
- **Roll back:** runbook section 8, "Roll back a bad redeploy". If the release ran a migration,
  restore the dump from step 1 instead of downgrading.

## 6. Backup, restore and recovery

- A systemd timer on the database VM dumps the whole `agentic_grc` database every day at 07:30 UTC
  into `/var/backups/agentic-grc`, and removes dumps older than 14 days. Manual `pre-*.dump` files
  stay until removed by hand.
- The dumps stay on the database VM: there is no copy on another machine yet.
- Uploaded evidence files are on the app VM (`/var/lib/agentic-grc/uploaded_evidence`) and are not
  in the dump.
- Procedures, all in [`runbook-vm.md`](runbook-vm.md) section 8: restoring a dump, checking that a
  dump restores (restore check, last passed on 5 Dec 2026), rolling back a release, and rebuilding
  a lost VM.

## 7. Maintenance

| Task | When | How |
|---|---|---|
| Restore check of the newest dump | Monthly, and before a release | Runbook section 8, "Verify a backup"; add a row to its results table |
| NVIDIA driver updates | Only together with a planned reboot | They are excluded from unattended upgrades; after the reboot, `nvidia-smi` must list the Tesla M10 (runbook section 7) |
| Pending reboot | After system updates | `ls /var/run/reboot-required`; reboot in a quiet period, then the runbook checks |
| Rotate credentials | When people leave the project, and after the final presentation | Database password (runbook section 2), Supabase secret key (Supabase dashboard, then `backend.env`), Gemini key (Aligo) |
| Microsoft 365 client secret | Before its expiry date | [`m365-tenant-setup.md`](m365-tenant-setup.md); an expired secret makes every collection fail |
| Report signing certificate | Before it expires (365 days for the test certificate) | [`report-certificate-signing.md`](report-certificate-signing.md) |
| Dependency updates | When CI's audits report a vulnerability | Update, run the full test suite, redeploy |
| Disk space and logs | Monthly | `df -h`; `sudo journalctl --vacuum-time=14d` |

## 8. Troubleshooting

The symptom table is section 7 of [`runbook-vm.md`](runbook-vm.md). Two problems seen at the end
of the project are outside the VMs:

| Symptom | Cause | What to do |
|---|---|---|
| `ssh` to the bastion fails with "Could not resolve hostname pai.udea.edu.co" (11 Dec 2026) | The university's DNS servers stopped answering | Ask GITA for the bastion's IP address and connect to it, keeping the host key of the name (`HostKeyAlias [pai.udea.edu.co]:22666` in `~/.ssh/config`), so the known host key still applies |
| The bastion answers but cannot reach the VMs, and the public URL returns `503` (12 Dec 2026) | The VM is off or unreachable inside the university network | Nothing can be fixed from the team's side. Report it to GITA with the time it started, what the bastion shows, and whether the database VM answers |

## 9. Access to hand over

Each of these is owned outside the repository. A new team needs its own access; do not share
accounts.

| Access | Owner | Notes |
|---|---|---|
| VM accounts and the bastion | GITA (Universidad de Antioquia) | One account per person, SSH keys |
| GitHub organization `agentic-grc-team` | Project team | Maintainer rights to merge and manage branch protection |
| Supabase project (Auth) | Project team | Dashboard access to manage users, keys and Redirect URLs |
| Gemini API key | Aligo | Synthetic data only |
| Microsoft 365 test tenant and its app registration | Aligo | Read-only Graph permissions; Aligo resets accounts and secrets |
| Jira project `AGRC` and the shared documentation | Project team and course | |

## 10. Known operational limits

- **Response time with the local model.** One model call takes 24–40 s on the Tesla M10, above the
  10 s target. Gemini meets it (p95 4.7 s) but only for synthetic data. Real client data needs a
  faster GPU or an approved hosted model.
- **One API process.** A light read-only load test with 6 signed-in users showed no errors; the
  single uvicorn process is the first limit. Interviews and uploads were not load tested.
- **Security hardening left for a production deployment** (runbook section 2): RLS is enabled
  without policies (isolation is enforced and tested in the API), `ufw` is inactive, port 80 on the
  app VM is open to the private network, and the security headers come from the university proxy.
- **Signatures:** reports are signed with the application key. Certificate signing is built and
  tested but not enabled, and the test certificate is self-signed, with no timestamp authority.
- **Microsoft 365:** validated only on Aligo's test tenant. The MFA registration report did not list
  three of its test accounts.
- **Backups** stay on the database VM, and evidence files are not in the dump.

## 11. Final release check

Fill this in after the final redeploy, on the VMs and through the public URL.

| Check | Command or place | Result |
|---|---|---|
| Deployed commit | `sudo -u agrc git -C /opt/agentic-grc describe --tags` | |
| Schema version | `alembic current` with `AGRC_ENV_FILE=/etc/agentic-grc/backend.env` | |
| Services | `systemctl is-active ollama agentic-grc-api nginx` | |
| Health through the public URL | `curl -s https://gita.udea.edu.co/agentic-grc/api/v1/health` | |
| Interview model | `AGRC_LLM_PROVIDER` in `backend.env`, and one interview turn | |
| Sign-in and an assessment | Public URL | |
| Demo reports signed again | Report view, signature state | |
| Pending reboot | `ls /var/run/reboot-required` | |
| Last backup | `systemctl list-timers agentic-grc-backup.timer` on the database VM | |
