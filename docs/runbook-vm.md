# Beta operations runbook (university VMs)

How to run the Beta from day to day: reach the VMs, change the configuration, start and stop the
services, read the logs, restart them and recover from failures. The first install is in
[`deployment-vm.md`](deployment-vm.md). File paths and service names below come from that guide
and from [`deploy/vm/`](../deploy/vm/).

> **Secrets stay out of this repo.** Never paste passwords, keys, tokens, connection strings or
> `.env` content into this file, an issue, a PR, a chat or a commit. Ask the team lead for VM
> access and for the values in `/etc/agentic-grc/backend.env`.

## At a glance

| VM | Services (systemd) | Logs | Data |
|---|---|---|---|
| `agentic-grc` (app) | `nginx`, `agentic-grc-api`, `ollama` | `journalctl -u <service>`, `/var/log/nginx/` | Evidence files in `/var/lib/agentic-grc/uploaded_evidence` |
| `db-agentic-grc` (database) | `postgresql`, `agentic-grc-backup.timer` | `/var/log/postgresql/`, `journalctl -u agentic-grc-backup` | Database `agentic_grc`, dumps in `/var/backups/agentic-grc` |

Public URL: `https://gita.udea.edu.co/agentic-grc/`. Request path:
university proxy → nginx `:80` → API `127.0.0.1:8000` → Ollama `127.0.0.1:11434` and PostgreSQL
on `db-agentic-grc:5432`.

## 1. Access

Both VMs are reached through the bastion `pai.udea.edu.co:22666`. Put this in your own
`~/.ssh/config`, using the account the team lead gave you:

```sshconfig
Host agrc-bastion
    HostName pai.udea.edu.co
    Port 22666
    User <your-user>

Host agentic-grc db-agentic-grc
    User <your-user>
    ProxyJump agrc-bastion
```

Then `ssh agentic-grc` or `ssh db-agentic-grc`. Use SSH keys, not passwords saved in files.

## 2. Configuration

The backend reads only `/etc/agentic-grc/backend.env` (`root:agrc`, mode `640`). The template, with
every variable and its Beta value, is [`deploy/vm/backend.env.example`](../deploy/vm/backend.env.example).

```bash
sudo -e /etc/agentic-grc/backend.env           # edit
sudo stat -c '%U:%G %a' /etc/agentic-grc/backend.env   # must print root:agrc 640
sudo systemctl restart agentic-grc-api         # the API reads the file only at startup
```

The frontend settings (`VITE_*`) are compiled into `frontend/dist` at build time. To change them,
rebuild as in step 7 of [`deployment-vm.md`](deployment-vm.md); restarting a service does not
pick them up.

Settings you are most likely to change:

| Need | Variable | Note |
|---|---|---|
| Interview turns fall back to keywords too often | `AGRC_LLM_TIMEOUT_S` | 60 s on the Beta since 2026-12-06 (AGRC-262): on the Tesla M10 the csf-0.3 calls take 24–35 s each, and 40 s still timed out now and then. Keep two calls per turn near the 120 s nginx/proxy timeout. If fallbacks come back, first check that Ollama is on the GPU (section 7) |
| Model unloads between interviews | `AGRC_LLM_KEEP_ALIVE` | Also `OLLAMA_KEEP_ALIVE` in `ollama.service` |
| Connect the Microsoft 365 test tenant, or a client secret expired | `MS365_*` | Follow [`m365-tenant-setup.md`](m365-tenant-setup.md); the API refuses to start if a value is missing |
| Database password rotated | `DB_PASSWORD` | Change it in PostgreSQL first (`sudo -u postgres psql -c '\password agentic_grc'`, which prompts and keeps it out of shell history), then here |

After changing a systemd unit file: `sudo systemctl daemon-reload` and then restart that service.

### Database and authentication security (checked 2026-12-06, AGRC-241)

| Area | Setting on the Beta | Check on the database VM |
|---|---|---|
| Where PostgreSQL listens | Only `localhost` and the database VM's private IPv6 address | `sudo ss -ltnp \| grep 5432` |
| Who can connect from the network | One `pg_hba.conf` rule: `hostssl agentic_grc agentic_grc <app VM IPv6>/128 scram-sha-256`. Every other remote connection is refused; local admin access uses `peer` | `sudo -u postgres psql -XAt -c "select type, database, user_name, address, auth_method from pg_hba_file_rules"` |
| Encryption in transit | `ssl = on`, minimum TLS 1.2; the API's connections negotiate TLS 1.3 | `sudo -u postgres psql -d agentic_grc -XAt -c "select a.usename, s.version from pg_stat_ssl s join pg_stat_activity a using (pid) where a.usename = 'agentic_grc'"` |
| Passwords | `password_encryption = scram-sha-256` | `sudo -u postgres psql -XAt -c "show password_encryption"` |
| App role | `agentic_grc` can log in but is not a superuser and cannot create roles or databases or bypass RLS | `sudo -u postgres psql -XAt -c "select rolsuper, rolcreaterole, rolcreatedb, rolbypassrls from pg_roles where rolname = 'agentic_grc'"` (all `f`) |
| Credentials | `DB_PASSWORD` and the Supabase keys live only in `/etc/agentic-grc/backend.env` (`root:agrc 640`), never in the repository | See above |
| Sign-in | Supabase Auth, reached through the nginx `/supabase/` proxy over IPv4 with certificate verification | Section 7, "Signing in…" row |

Known limitations, accepted for the Beta:

- **RLS is enabled on the app tables but has no policies.** Organization isolation is enforced by
  the API, and `backend/tests/test_authorization_matrix.py` checks it on every organization-scoped
  route (AGRC-239). Because `agentic_grc` owns most tables, RLS without policies does not restrict
  the app role; it only blocks other non-owner roles.
- **The host firewall (`ufw`) is inactive on both VMs.** PostgreSQL only listens on private
  addresses and `pg_hba.conf` accepts only the app VM, and the VMs are reachable only through the
  university jump host. Turning `ufw` on is a hardening step for a production deployment (Aligo
  infrastructure).

### HTTPS and network access (checked 2026-12-09, AGRC-196)

TLS ends at the university's Apache reverse proxy; it forwards to nginx on the app VM over the
private network. Checked from a laptop outside the university network, unless the row says the VM.

| Area | Result | Check |
|---|---|---|
| Certificate | `CN=*.udea.edu.co`, organization-validated, issued by GlobalSign GCC R46 OV TLS CA 2025, valid until 24 April 2027 | `openssl s_client -connect gita.udea.edu.co:443 -servername gita.udea.edu.co </dev/null 2>/dev/null \| openssl x509 -noout -subject -issuer -dates` |
| TLS versions | TLS 1.2 and TLS 1.3 accepted; TLS 1.1 refused by the server (`alert protocol version`) | `curl.exe -sI --tls-max 1.2 …` and `--tlsv1.3` (Windows); on the VM `openssl s_client … -tls1_1 -cipher 'DEFAULT:@SECLEVEL=0'` |
| HSTS | `Strict-Transport-Security: max-age=31536000; includeSubDomains; preload`, set by the university proxy | `curl -sI https://gita.udea.edu.co/agentic-grc/` |
| Plain HTTP | `http://gita.udea.edu.co/agentic-grc/` gives no response: nothing is served unencrypted. With HSTS, browsers go to HTTPS anyway | `curl -sI http://gita.udea.edu.co/agentic-grc/` |
| App over HTTPS | `GET /agentic-grc/api/v1/health` → `{"status":"ok"}` | `curl -s https://gita.udea.edu.co/agentic-grc/api/v1/health` |
| Security headers | Set by the university proxy: `X-Frame-Options: SAMEORIGIN`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy`, a Content-Security-Policy, CORS limited to `https://gita.udea.edu.co` | Same `curl -sI` |
| Listening ports (app VM) | API `127.0.0.1:8000` and Ollama `127.0.0.1:11434` only; nginx `:80` on all interfaces, for the proxy | `sudo ss -ltnp \| grep -E ':(80\|8000\|11434)\b'` (on the VM) |
| Host firewall (app VM) | `ufw` inactive | `sudo ufw status verbose` (on the VM) |

The VM cannot reach its own public URL (requests hang), so run the HTTPS checks from outside.

Known limitations of the HTTPS setup, accepted for the Beta:

- **Port 80 on the app VM is open to the private network.** With `ufw` inactive, another host on
  the university network could reach nginx directly over HTTP, bypassing the proxy. Hardening for
  a production deployment: allow port 80 only from the proxy's address.
- **The proxy's Content-Security-Policy allows `'unsafe-inline'` and `'unsafe-eval'`**, and the
  headers come from the university's proxy, not from the app. A production deployment should set
  its own, stricter policy.
- **Plain HTTP gives no response instead of redirecting.** Harmless, because of HSTS and because
  the public link is HTTPS, but a first visit typed as `http://` fails instead of being redirected.

## 3. Start, stop and status

Start order matters: database first, then the model, then the API, then nginx. systemd already
starts `agentic-grc-api` after `ollama` on the app VM, but it does not wait for the database VM.

```bash
# database VM
sudo systemctl start postgresql
# app VM
sudo systemctl start ollama agentic-grc-api nginx

# status
systemctl is-active ollama agentic-grc-api nginx       # app VM: three "active"
systemctl is-active postgresql                         # database VM
systemctl list-timers agentic-grc-backup.timer         # database VM: next backup run

# stop (the reverse order)
sudo systemctl stop nginx agentic-grc-api ollama       # app VM
sudo systemctl stop postgresql                         # database VM
```

All services are enabled, so they come back on their own after a reboot.

## 4. Health checks

Run these on the app VM after any start, restart or redeploy:

```bash
curl -s http://127.0.0.1/api/v1/health                  # {"status":"ok"} through nginx
curl -s http://127.0.0.1:8000/api/v1/health             # same, straight to the API
curl -s http://127.0.0.1:11434/api/ps                   # llama3.1:8b listed = model loaded
timeout 3 bash -c '</dev/tcp/db-agentic-grc/5432' && echo "database port open"
```

The health endpoint does not touch the database or the model. To confirm the whole chain, log in
at the public URL and open an assessment. To load the model by hand (for example, before a demo):

```bash
cd /opt/agentic-grc/backend
sudo -u agrc env AGRC_ENV_FILE=/etc/agentic-grc/backend.env ../.venv/bin/python -m app.cli warm-up-model
```

## 5. Logs

```bash
# app VM
sudo journalctl -u agentic-grc-api -f                   # API, live
sudo journalctl -u agentic-grc-api --since "1 hour ago"
sudo journalctl -u ollama -n 200                        # model server
sudo tail -f /var/log/nginx/access.log /var/log/nginx/error.log

# database VM
sudo tail -n 200 /var/log/postgresql/postgresql-*-main.log
sudo journalctl -u agentic-grc-backup -n 50             # last backup runs
sudo -u postgres ls -lh /var/backups/agentic-grc       # backups present and recent (the folder is postgres-only)
```

Add `-b` to `journalctl` to see only the current boot. Logs can contain interview content; do not
copy them outside the VMs, and remove assessment text before you quote a log in an issue.

## 6. Restart

```bash
sudo systemctl restart agentic-grc-api      # after a config change or redeploy
sudo systemctl restart ollama               # model hung or out of GPU memory; the API restart reloads it
sudo nginx -t && sudo systemctl reload nginx   # after an nginx config change (no downtime)
sudo systemctl restart postgresql           # database VM; the API reconnects on the next request
```

After a full VM reboot, run the checks in section 4. Wait for the model warm-up: the first
interview turn after a reboot is slower.

## 7. Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| Public URL does not answer | nginx down, or the university proxy cannot reach the app VM | `systemctl status nginx`; `curl http://127.0.0.1/` on the VM. If it works locally, report it to the proxy admins |
| `502 Bad Gateway` | API not running | `journalctl -u agentic-grc-api -n 100`, fix the cause, restart the API |
| `504 Gateway Timeout` on an interview turn | Model slower than the 120 s proxy timeout | `curl .../api/ps` to check the model is loaded; run `warm-up-model`; check `journalctl -u ollama` |
| Turns answer but follow-ups look generic | The agent used the keyword fallback | The interpretation trace says why: `output.fallback.reason` is `timeout` (with `latency_ms` near `AGRC_LLM_TIMEOUT_S`), `unavailable` or `invalid_output`, and a successful call keeps `output.model_timings` (prompt and output tokens and milliseconds). For a timeout, check `/api/ps` and the Ollama log and adjust `AGRC_LLM_TIMEOUT_S` (section 2) |
| Many turns fall back to keywords; Ollama calls end with `500` at the timeout (`journalctl -u ollama \| grep '/api/chat'`); about 3–4 tokens/s | Ollama is running on the CPU. Usually an unattended upgrade replaced the NVIDIA driver while the old kernel module stayed loaded: `nvidia-smi` prints `Failed to initialize NVML: Driver/library version mismatch`, and `journalctl -u ollama -b \| grep "inference compute"` shows `library=cpu` and `total_vram="0 B"` (AGRC-262, 2026-12-04) | Reboot the app VM so the new driver loads, then check `nvidia-smi` lists the Tesla M10 and the Ollama log shows `library=Vulkan` and `offloaded 33/33 layers to GPU`. Keep the NVIDIA packages out of unattended upgrades (step 2 of the app VM in [`deployment-vm.md`](deployment-vm.md)), and update them by hand only when a reboot is planned |
| nginx is `failed` after an unattended upgrade; `journalctl -u nginx` shows `host not found in upstream "<ref>.supabase.co"` | The installed Supabase location still has a static `proxy_pass` by name, so nginx needs DNS to start, and DNS failed at that moment (2026-12-04) | `sudo systemctl start nginx` once DNS answers. To stop it happening again, install the current `location /supabase/` (resolver and variable, AGRC-241); with it nginx starts without DNS |
| API restarts in a loop | Bad value in `backend.env`, or the database is unreachable | Read the first error in `journalctl -u agentic-grc-api -b`; check the database port (section 4) |
| Database errors in the API log | PostgreSQL down, `pg_hba.conf` or SSL rejecting the app VM | `systemctl status postgresql` and the PostgreSQL log on the database VM |
| Login works in Supabase but the app refuses the user | User missing from `auth.users` on the database VM | Insert the user as in step 5 of the database setup in [`deployment-vm.md`](deployment-vm.md) |
| Sign-in stays on "Signing in…" for about a minute, sometimes; nginx `error.log` shows `upstream timed out … while connecting to upstream` with an `upstream` address starting with `64:ff9b::` | The installed nginx site predates AGRC-241: it proxies to Supabase by name resolved at start, including NAT64 addresses that never connect from the VM, so some requests wait for the 60 s connect timeout. Restarting nginx does not help | Install the current [`nginx/agentic-grc.conf`](../deploy/vm/nginx/agentic-grc.conf) (IPv4-only `resolver`) as in [`deployment-vm.md`](deployment-vm.md). Check: `curl -6 -m 10 https://<ref>.supabase.co/auth/v1/health` times out while `curl -4` answers `401` quickly; after the fix, `for i in $(seq 20); do curl -s -o /dev/null -w '%{time_total}\n' http://127.0.0.1/supabase/auth/v1/health; done` stays under 1 s |
| Sign-in fails and `access.log` shows `POST /supabase/auth/v1/token…` with `401` | Frontend built with a wrong publishable key (a wrong password answers `400`) | Rebuild the frontend as in step 7 of [`deployment-vm.md`](deployment-vm.md), taking the key from `backend.env` |
| Blank page or missing assets | Frontend built without `VITE_BASE_PATH=/agentic-grc/` | Rebuild (step 7) and run the `grep` check from the guide |
| "Collect Microsoft 365 configuration" shows an error | Collection off, secret expired, a permission missing, or no outbound HTTPS | Look up the message in section 7 of [`m365-tenant-setup.md`](m365-tenant-setup.md) |
| Disk full | Old dumps, logs or evidence | `df -h`; `sudo journalctl --vacuum-time=14d`; dumps older than 14 days are already deleted |

## 8. Recovery

### Roll back a bad redeploy

```bash
cd /opt/agentic-grc
sudo -u agrc git log --oneline -10            # find the last good commit
sudo -u agrc git checkout <good-commit>
sudo -u agrc .venv/bin/pip install -r backend/requirements.txt
# rebuild the frontend (step 7 of deployment-vm.md), then:
sudo systemctl restart agentic-grc-api
```

If the bad release ran a database migration, rolling back the code is not enough: restore the
database from the dump taken before the release (next section). Do not run `alembic downgrade` on
the Beta unless you have checked that the migration's downgrade keeps the data. To return to the
normal state later: `sudo -u agrc git checkout main && sudo -u agrc git pull`.

### Restore the database from a backup

The nightly dump covers the whole `agentic_grc` database, including the `auth.users` stand-in and
the LangGraph checkpoints in `agentic_grc_private`. Take a fresh dump before restoring, so the
restore can be undone.

```bash
# app VM: stop writes
sudo systemctl stop agentic-grc-api

# database VM
# run from a directory postgres can read: from your home, find fails at the end ("Failed to restore initial working directory")
cd /tmp && sudo -u postgres /usr/local/bin/agentic-grc-backup; cd -   # safety dump of the current state
sudo -u postgres ls -lt /var/backups/agentic-grc | head      # choose the dump to restore
sudo -u postgres pg_restore --clean --if-exists -d agentic_grc /var/backups/agentic-grc/agentic_grc-<timestamp>.dump

# app VM
sudo systemctl start agentic-grc-api
```

Then run the checks in section 4 and log in. Interviews resume from the restored checkpoints.

### Verify a backup (restore check)

A dump is only known to be good once it has been restored. This check restores the newest dump
into a separate database, `agentic_grc_restore_check`, compares it with the live database and
removes it. The live `agentic_grc` is only read, and the API keeps running. Copy
[`postgres/restore-check.sql`](../deploy/vm/postgres/restore-check.sql) to `/tmp` on the database
VM first, like the other `deploy/vm/` files.

```bash
# database VM
systemctl list-timers agentic-grc-backup.timer --no-pager    # last and next run
sudo journalctl -u agentic-grc-backup -n 10 --no-pager        # the last runs succeeded
sudo -u postgres ls -l --time-style=+%Y-%m-%dT%H:%M:%S%z /var/backups/agentic-grc
DUMP=$(sudo -u postgres sh -c 'ls -t /var/backups/agentic-grc/agentic_grc-*.dump | head -1')
sudo -u postgres pg_restore --list "$DUMP" | sed -n '2,12p'   # "Archive created at" is the backup time
df -h /var/lib/postgresql                                     # room for a second copy of the database

sudo -u postgres dropdb --if-exists agentic_grc_restore_check   # leftover from an interrupted check
sudo -u postgres createdb -O agentic_grc -E UTF8 -T template0 agentic_grc_restore_check
sudo -u postgres pg_restore --exit-on-error --single-transaction -d agentic_grc_restore_check "$DUMP"
for db in agentic_grc agentic_grc_restore_check; do
  sudo -u postgres psql -d "$db" -XAt -F ' | ' -f /tmp/restore-check.sql > /tmp/rc-$db.txt
done
diff /tmp/rc-agentic_grc.txt /tmp/rc-agentic_grc_restore_check.txt   # "<" live, ">" restored

# The app role can read the copy, and append-only tables still reject changes (expect an ERROR).
sudo -u postgres psql -d agentic_grc_restore_check -X <<'SQL'
BEGIN;
SET ROLE agentic_grc;
SELECT count(*) FROM public.organizations;
UPDATE public.decision_traces SET id = id WHERE id = (SELECT id FROM public.decision_traces LIMIT 1);
ROLLBACK;
SQL
sudo -u postgres dropdb agentic_grc_restore_check
rm /tmp/rc-*.txt
```

`restore-check.sql` counts the rows of every table in `public`, `auth` and `agentic_grc_private`,
so tables added by later migrations are covered without editing it. The check passes when:

- `pg_restore` ends without an error.
- The Alembic version, table counts, trigger count, tables with RLS enabled, RLS policies, table
  owners and the grants fingerprint are the same in both databases.
- The only other differences are rows created after the backup time: the live database may have
  more rows than the restored one, never fewer, and its "newest" lines are after the backup time.
- `database ACL` differs as expected: see the paragraph below.
- The app role reads the copy, and the `UPDATE` fails with "decision_traces is append-only".

The restored database is a full copy of the Beta data: drop it as soon as the comparison is done.

`pg_dump` does not keep database-level permissions, so a database restored from a dump accepts
connections from every role until the grants are applied again (see [A VM is lost](#a-vm-is-lost)).
Restoring over the live database (previous section) keeps them.

| Date | Dump checked (`Archive created at`) | Result | Notes |
|---|---|---|---|
| 2026-11-21 | `agentic_grc-20261121T073023Z.dump`, created 2026-11-21 07:30:23 UTC (304 KB, PostgreSQL 18.6) | Passed | Restored on `db-agentic-grc` without errors. Same Alembic version (`20261116_0011`), tables, 8 triggers and row counts as the live database (10 assessments, 103 interview turns, 201 checkpoints; newest data 2026-11-18). Nightly runs succeeded every day from 18 to 21 Nov. The manual `pre-*.dump` files are outside the 14-day cleanup and stay until removed by hand. |
| 2026-12-05 | `agentic_grc-20261204T073023Z.dump`, created 2026-12-04 07:30:23 UTC (3.1 MB, PostgreSQL 18.6) | Passed | Restored on `db-agentic-grc` without errors (AGRC-242). Same Alembic version (`20261202_0021`), 36 tables, 12 triggers, 30 tables with RLS enabled and no policies, same owners and the same 256 table grants as the live database. The copy had 20 assessments, 374 interview turns, 29 evidence files and 716 checkpoints (newest data 2026-12-03 22:56 UTC); the live database had only newer rows on top. Only the database ACL differed (expected). The app role read the copy and `decision_traces` still rejected `UPDATE`. Nightly runs succeeded every day from 20 Nov to 4 Dec; dumps older than 14 days are removed by the backup script. |
| 2026-11-21 | Local rehearsal on PostgreSQL 18.7 with migrations up to `20261116_0011` and demo data | Passed | Same counts and triggers; the app role could read the copy, and the append-only triggers still rejected `UPDATE`. |

### Known limitations of the backups

- **The dumps stay on the database VM.** If `db-agentic-grc` is lost, its dumps are lost with it.
  There is no off-VM copy yet, because the destination has to be storage approved for
  organizational data (ADR 0003). Until the team agrees on one, copy a recent dump off the VM
  before risky maintenance.
- **Evidence files are not in the nightly backup.** They live on the app VM (next section) and are
  only copied by hand.
- **At most one day of data can be lost.** `pg_dump` runs once a night and WAL archiving is off
  (`archive_mode = off`), so there is no point-in-time recovery between dumps. Take a manual dump
  before a deployment or a migration (`pre-*.dump`).
- **A restored database needs its database-level grants applied again** (previous section).

### Evidence files

Uploaded evidence is stored on the app VM in `/var/lib/agentic-grc/uploaded_evidence`, not in the
database, so **the nightly dump does not include it**. Database rows that point to evidence are
restored, but the files are not. Before maintenance, or after a demo with new uploads, copy the
folder off the VM to storage approved for this data:

```bash
sudo tar -czf /tmp/evidence-$(date -u +%Y%m%d).tar.gz -C /var/lib/agentic-grc uploaded_evidence
# restore: stop the API, extract into /var/lib/agentic-grc, then:
sudo chown -R agrc:agrc /var/lib/agentic-grc/uploaded_evidence
```

Delete the archive from `/tmp` once it has been copied.

### A VM is lost

1. Rebuild it from [`deployment-vm.md`](deployment-vm.md): section 1 for the database VM,
   section 2 for the app VM.
2. Database VM: create the role and the empty database (steps 1 to 3), restore the latest dump
   with `sudo -u postgres pg_restore --exit-on-error -d agentic_grc <dump>` instead of steps 4 and
   5, then apply `auth-users-grants.sql` (step 4): the dump does not include the database-level
   grants. The dumps live on the database VM itself, so if that VM is lost they are lost too unless
   a copy was kept elsewhere.
3. App VM: write `backend.env` again from the template and the values the team lead holds. Restore
   the evidence archive if you have one.
4. Run the checks in section 4.
