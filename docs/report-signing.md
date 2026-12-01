# Signed report versions

Agentic GRC can freeze a completed assessment report as an immutable PDF version and sign its
SHA-256 digest with Ed25519. This protects the report's integrity: changing even one byte causes
verification to report the uploaded PDF as modified.

This is an application-level integrity signature, not a qualified electronic signature or a claim
about the legal identity of the consultant.

## Local setup

From `backend`, generate a key once and copy the printed line into the local `.env` file:

```powershell
python -m app.cli generate-report-signing-key
```

Never commit or expose `REPORT_SIGNING_PRIVATE_KEY`. Back it up through the same secret-management
process as other production credentials: losing it prevents new versions from using the same key,
while exposing it allows an attacker to create apparently authentic signatures.

Apply the database migration before starting the API:

```powershell
alembic upgrade head
```

`APP_BASE_URL` must be the public frontend origin because it is embedded in the PDF's verification
QR code. For the local frontend it defaults to `http://127.0.0.1:4178`.

## Flow

1. An active consultant or platform administrator opens a completed assessment report.
2. **Finalize and sign report** creates an immutable version. Demo and incomplete reports are
   rejected.
3. The backend freezes the report JSON snapshot, renders the exact PDF, hashes its bytes with
   SHA-256, signs that digest with Ed25519, and stores the PDF, digest, signature, public key, key ID,
   signer, timestamp, and version number.
4. Subsequent PDF downloads return the stored signed bytes rather than regenerating the document.
5. The PDF contains a visible signature block and QR link to `/verify-report/{report_id}`. That
   public page accepts a PDF upload and reports `valid`, `modified`, `revoked`, or
   `invalid_signature`.
6. A changed report is never written over an old signed version. It becomes version 2, 3, and so
   on. Identical content cannot be signed twice merely because the preview generation time changed.
7. An authorized consultant can revoke a signature with a reason. Revocation preserves the signed
   PDF and audit data but makes the public verification page show the revoked state immediately.

The private key is read only by the backend. It is never stored in PostgreSQL, returned through the
API, embedded in the PDF, or exposed to the frontend.

## Security boundaries and rotation

The public verification endpoint exposes status, version, timestamp, key ID and fingerprints,
not the internal revocation reason. Invalid signing configuration disables new signing without
preventing existing report verification. Upload verification is limited to 25 MiB per file;
production ingress should also enforce request size and rate limits.

To rotate the signing key, replace the backend secret and restart the API. Existing versions
retain their original public keys and remain verifiable. A compromised key requires incident
response and revocation of affected reports; rotation alone does not invalidate old signatures.

A database trigger prevents changes to signed content and permits a one-way revocation transition.
The signer user reference may become null on user deletion. Existing tenant/assessment cascade
deletion policies remain in effect. This is not write-once storage or protection against a
privileged database administrator who can disable triggers or replace records. Verification trusts
the application's stored public keys and database; independent external trust is not provided.
