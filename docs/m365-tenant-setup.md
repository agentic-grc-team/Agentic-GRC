# Microsoft 365 test tenant setup (HU-28)

How to connect Agentic GRC to Aligo's Microsoft 365 test tenant, so that a consultant can collect
the tenant's identity settings from the assessment page (AGRC-159). The steps for Aligo are in
sections 1 to 4; the steps for our team are in sections 5 to 8. The code is in
[`backend/app/services/m365/`](../backend/app/services/m365/); the stored data is described in
[`backend/DATABASE.md`](../backend/DATABASE.md).

> **Secrets stay out of this repo.** The client secret is a credential for the tenant. Never paste
> it into this file, an issue, a PR, a chat, an email or a commit (ADR 0003). It only goes into
> `/etc/agentic-grc/backend.env` on the app VM, written by the team lead.

**Scope.** The MVP reads only Aligo's test tenant (Halverston Community Bank scenario). Tenant
data counts as organizational data under [ADR 0003](decisions/0003-interview-data-governance.md),
so do not connect a customer tenant. Access is read-only: the app signs in with its own identity
(client credentials) and only sends `GET` requests to Microsoft Graph.

## Status (8 Dec 2026)

Aligo answered our questions on the test tenant:

| Item | Aligo's answer |
|---|---|
| Admin consent | Aligo's Global Administrator of the test tenant registers the app and grants admin consent |
| Permissions | The six read-only application permissions in section 2 are approved as requested |
| Licence | Microsoft Entra ID P1: every check can run (section 4) |
| Data | Test data only, on a fictitious domain. No customer data |
| Tenant ID, client ID, access window | Sent by 10 Dec 2026 |
| Client secret | Sent through a one-time link, with its expiry recorded (section 3) |

The tenant is linked to the **Aligo Demo** organization on the deployed app (team decision, 8 Dec):
that is the `MS365_ORGANIZATION_ID` in section 5. The app VM reaches `login.microsoftonline.com` and
`graph.microsoft.com` (checked 8 Dec, section 5, step 2).

## Who does what

| Step | Owner | Done when |
|---|---|---|
| 1. Confirm the tenant and who can grant admin consent | Aligo | We have a named contact with the Global Administrator or Privileged Role Administrator role |
| 2. Register the app and add the permissions | Aligo | The app has the six permissions below, with admin consent granted |
| 3. Create the client secret and hand it over | Aligo and the team lead | The secret is in `backend.env` on the app VM, and nowhere else |
| 4. Report the tenant licence | Aligo | We know whether the tenant has Microsoft Entra ID P1 |
| 5–6. Configure Agentic GRC and run a collection | Our team | The four checks appear in the assessment report |
| 8. Clean up at the end of the project | Aligo and our team | The secret is deleted and collection is turned off |

## 1. What we need from Aligo

- The tenant's **Directory (tenant) ID** and the **Application (client) ID** of the app below.
  Neither is a secret.
- Someone who can **grant admin consent** for application permissions on Microsoft Graph. That
  needs the Global Administrator or Privileged Role Administrator role.
- The tenant's **Entra ID licence** (section 4).
- Agreement on how the client secret reaches the team lead (section 3).

## 2. Register the app (Aligo)

In the [Microsoft Entra admin center](https://entra.microsoft.com):

1. **Identity → Applications → App registrations → New registration.**
   - Name: `Agentic GRC (read-only)`.
   - Supported account types: **Accounts in this organizational directory only**.
   - Redirect URI: leave empty. The app never signs a user in.
2. On the app's **Overview**, note the **Application (client) ID** and the
   **Directory (tenant) ID**.
3. **API permissions → Add a permission → Microsoft Graph → Application permissions.** Add these
   six, and remove the delegated `User.Read` that the portal adds by default:

   | Permission | What the app reads with it |
   |---|---|
   | `Organization.Read.All` | Tenant name and verified domains (`/organization`), licences (`/subscribedSkus`) |
   | `Policy.Read.All` | Security defaults and Conditional Access policies |
   | `RoleManagement.Read.Directory` | Members of the Global Administrator role |
   | `User.Read.All` | Users: name, sign-in name, enabled, type, creation date |
   | `AuditLog.Read.All` | Last sign-in of each user (`signInActivity`) and the MFA registration report |
   | `UserAuthenticationMethod.Read.All` | The MFA registration report (`userRegistrationDetails`) |

   All of them are read permissions. None of them lets the app change the tenant.
4. Select **Grant admin consent for <tenant>**. Every permission must show the status
   **Granted for <tenant>**. Without consent, every collection fails with a permission error
   (section 7).

## 3. Create and hand over the client secret (Aligo and the team lead)

1. **Certificates & secrets → Client secrets → New client secret.** Use the description
   `Agentic GRC Beta` and the shortest expiry that covers the project. The secret value is shown
   only once.
2. Hand the value over in a way that does not leave a copy behind. Aligo sends it through a
   **one-time link**:
   - the team lead opens the link only when ready to write the value, signed in to the app VM;
   - types the value into `backend.env` (section 5, step 3) and saves it;
   - does not copy it anywhere else: no clipboard manager, file, chat, screenshot or note.

   If the link was opened by mistake or expired before the value was saved, ask Aligo for a new
   secret instead of trying to recover the old one. Email, chat, Jira and documents are not
   acceptable channels.
3. Note the secret's expiry date and the end of the access window that Aligo records in the team's
   calendar. An expired secret makes every collection fail with a sign-in error (section 7), and
   collection must be turned off when the window ends (section 8).

## 4. Check the tenant licence (Aligo)

In the Entra admin center, the **Overview** page shows the licence (Microsoft Entra ID Free, P1
or P2). **Billing → Licenses → All products** lists the subscriptions. For example, Microsoft 365
Business Premium includes P1; Business Basic and Standard do not.

Without P1, Microsoft Graph does not return some data. Agentic GRC records these parts as
**not available** instead of failing the collection:

| Data | Without P1 | Effect on the checks |
|---|---|---|
| Conditional Access policies | Not available | The MFA check (PR.AA-03) can only pass through security defaults |
| Sign-in activity | Not available | The inactive-accounts check (PR.AA-01) shows "Not available" |
| MFA registration report | Not available | The MFA registration check (PR.AA-03) shows "Not available" |

The Global Administrators check (PR.AA-05) works on every licence.

## 5. Configure Agentic GRC (team lead)

1. Find the ID of the Agentic GRC organization that represents the test tenant (**Aligo Demo**).
   On the database VM:

   ```bash
   sudo -u postgres psql agentic_grc -c "SELECT id, name FROM organizations WHERE name = 'Aligo Demo';"
   ```

   Only this organization may read the tenant: any other gets a "not linked" error.
2. Check that the app VM can reach Microsoft. Both commands should print an HTTP code such as
   `200`, `302` or `401` within a few seconds, not an error or a timeout:

   ```bash
   curl -sS -o /dev/null -w '%{http_code}\n' https://login.microsoftonline.com/common/discovery/keys
   curl -sS -o /dev/null -w '%{http_code}\n' https://graph.microsoft.com/v1.0/
   ```

   If they fail, ask the university network admins to allow outbound HTTPS to
   `login.microsoftonline.com` and `graph.microsoft.com`.
3. Add the values to `/etc/agentic-grc/backend.env` (`sudo -e`, see section 2 of
   [`runbook-vm.md`](runbook-vm.md)):

   ```dotenv
   MS365_DATA_MODE=graph
   MS365_TENANT_ID=<Directory (tenant) ID>
   MS365_CLIENT_ID=<Application (client) ID>
   MS365_CLIENT_SECRET=<typed in by hand, never pasted from a chat>
   MS365_ORGANIZATION_ID=<organization ID from step 1>
   ```

4. `sudo systemctl restart agentic-grc-api`. If a value is missing, the API does not start and
   `journalctl -u agentic-grc-api -b` names it (for example `MS365_DATA_MODE=graph requires
   MS365_CLIENT_SECRET.`).

`MS365_DATA_MODE=sample` reads bundled synthetic data instead of a tenant, through the same code.
Use it to rehearse the demo. It is refused when `APP_ENVIRONMENT=production`.

## 6. Run a collection and check the result (our team)

1. Sign in as a consultant or administrator of the organization, open the assessment and select
   **Collect Microsoft 365 configuration**. Representatives do not see this panel.
2. The panel shows the collection date, the source (`Microsoft Graph`) and the four checks, each
   with the tenant settings it came from (`tenant_configuration:<snapshot>/<path>`):

   | Check | Subcategory | Passes when |
   |---|---|---|
   | MFA is required for all users | PR.AA-03 | Security defaults are on, or an enforced Conditional Access policy requires MFA for all users and apps |
   | Accounts without an MFA method | PR.AA-03 | Every enabled member account has registered an MFA method (guests and disabled accounts are not counted) |
   | Number of Global Administrators | PR.AA-05 | 2 to 4 Global Administrators |
   | Accounts inactive for 90+ days | PR.AA-01 | Every enabled account signed in within 90 days |

3. Open the report. The "Microsoft 365 configuration evidence" section of the preview, section 7
   of the PDF and `report.tenant_evidence` in the JSON export show the same results with their date.
4. Each collection adds a new dated snapshot; the report uses the newest one. A failed collection
   stores nothing.

The checks are evidence for their subcategory. They never set a control's status; the agent and
the expert review still decide it.

## 7. Troubleshooting

The panel shows the error the API returns. Secrets never appear in these messages.

| Message | Likely cause | What to do |
|---|---|---|
| `Microsoft 365 collection is turned off (MS365_DATA_MODE=disabled).` | Collection not configured | Section 5 |
| `This organization is not linked to the configured Microsoft 365 tenant.` | `MS365_ORGANIZATION_ID` is another organization | Check the ID (section 5, step 1) |
| `Could not reach the Microsoft sign-in service…` or `Could not reach Microsoft Graph…` | No outbound HTTPS from the app VM | Section 5, step 2 |
| `Microsoft rejected the app sign-in (invalid_client)…` | Wrong or expired client secret | Ask Aligo for a new secret (section 3) |
| `Microsoft rejected the app sign-in (unauthorized_client)…` or `(invalid_request)…` | Wrong client ID or tenant ID | Compare with the app's Overview page (section 2, step 2) |
| `Microsoft Graph refused to read <path> (Authorization_RequestDenied)…` | A permission is missing or has no admin consent | Section 2, steps 3 and 4. The path names the data that was refused |
| `Microsoft Graph answered 429…` or `5xx…` | Graph throttling or an outage | Try again later |
| A check shows "Not available" | The tenant has no Entra ID P1 | Expected (section 4) |

## 8. End of the project

1. When the access window ends, or at the end of the project if it comes first, set
   `MS365_DATA_MODE=disabled` in `backend.env`, remove `MS365_CLIENT_SECRET`, and restart the API.
2. Ask Aligo to delete the client secret, or the whole app registration, in the Entra admin center.
3. The snapshots stay in the database with the assessment. Delete them together with the
   assessment data, following the retention rules of ADR 0003.
