# AGRC-279 — Certificate-based report signing runbook

## Scope and trust model

A consultant explicitly approves a completed non-demo assessment and supplies their full name. The authenticated email and server UTC approval time are recorded alongside that self-declared name in the signed artifacts. The certificate represents Aligo, not the individual consultant. A self-signed test certificate is sufficient for project acceptance, not a publicly trusted or qualified production signature. Use synthetic test data for the acceptance exercise.

- PDF: embedded PAdES baseline B (RSA/SHA-256, DocMDP no changes).
- JSON: detached DER CMS/PKCS#7 signature over the exact exported bytes, using the same certificate. The ZIP pairs the immutable JSON and `.json.p7s` for one report ID.
- The existing Ed25519 signature covers the final PAdES PDF byte-for-byte. The application verification page continues to support legacy signatures and application-level revocation. Offline Acrobat/CMS verification proves document integrity and certificate trust, not current application-level revocation. No timestamp authority or long-term validation is configured.
- A comparison export and the separate Cynomi export are not covered by this signature. The current preview may differ from a signed version. Never reserialize the signed JSON before verification.

## 1. Create the test certificate (OpenSSL 3.x)

Run outside the repository in a private directory, with a restrictive umask on Linux. On Windows use an access-restricted directory and OpenSSL from an approved installation (Git for Windows may provide it). Do not copy keys into the repository, ticket, logs, or chat. Choose strong unique passphrases when prompted.

```sh
umask 077
mkdir -p "$HOME/agrc-report-cert"
cd "$HOME/agrc-report-cert"
openssl req -x509 -newkey rsa:3072 -sha256 -days 365 \
  -keyout aligo-test.key.pem -out aligo-test.cert.pem \
  -subj '/O=Aligo/CN=Aligo Test Report Signing' \
  -addext 'basicConstraints=critical,CA:FALSE' \
  -addext 'keyUsage=critical,digitalSignature,nonRepudiation'
openssl pkcs12 -export -inkey aligo-test.key.pem -in aligo-test.cert.pem \
  -name 'Aligo Test Report Signing' -out aligo-test.p12
openssl x509 -in aligo-test.cert.pem -noout -subject -dates -fingerprint -sha256
openssl x509 -in aligo-test.cert.pem -outform DER -out aligo-test.cer
```

Store the encrypted key/PKCS#12 and passphrases securely; only the public `.cert.pem`/`.cer` may be shared for trust establishment. Keep a protected backup and verify the certificate SHA-256 fingerprint over an authenticated channel before trusting it.

## 2. Deploy (backend only)

Install updated requirements, back up the database, and run `alembic upgrade head` and `alembic check` using the deployment environment. Place the password-protected PKCS#12 outside the repository in a directory accessible only to the backend service account (Linux directory mode 0700 and bundle mode 0600, appropriate ownership). Set the following in the protected backend environment, not frontend settings or Git:

```dotenv
REPORT_CERTIFICATE_SIGNING_REQUIRED=true
REPORT_CERTIFICATE_PATH=/absolute/private/path/aligo-test.p12
REPORT_CERTIFICATE_PASSWORD=<secret from protected store>
REPORT_SIGNING_PRIVATE_KEY=<existing Ed25519 key>
```

Restart the service. Keep the existing Ed25519 key configuration; existing signatures retain their stored public keys. If the certificate is missing, expired, invalid, or the password is incorrect, new signing fails closed in certificate mode. Do not turn off certificate-required mode to bypass a failure. Keep the live environment on the approved data policy. Test in an isolated environment first. Preserve signed artifacts when rotating certificates; do not re-sign old reports in place. Migration downgrade is blocked when certificate-signed artifacts exist.

## 3. Manual acceptance in the application

1. Sign in as an active consultant for a completed non-demo assessment. Click Finalize and sign report (or Sign new version), enter the consultant name, and explicitly confirm approval.
2. Download the PDF and the **Download signed JSON + signature** ZIP. Extract the ZIP. Check that the PDF and JSON contain the consultant name, authenticated email and approval time. Confirm the JSON approval certificate fingerprint matches the deployment certificate.
3. Open the PDF in Adobe Acrobat Reader. Open the Signatures panel, inspect the certificate details and compare the fingerprint with the trusted test certificate. In Preferences > Signatures > Identities & Trusted Certificates > More, import the public certificate (never the P12/private key); mark it trusted for signed documents and, if needed, certified documents. Revalidate the signature. UI names may vary by Reader version. Do not broadly trust unknown certificates.
4. Confirm the signature is valid and the document has not been modified. Capture a screenshot showing the signature status and certificate subject for the Jira task. Do not include real client data or private keys in the screenshot.
5. Verify the original PDF through the existing application verification page; expect valid. Modify one byte of a *copy* of the PDF and verify it again; expect modified. Acrobat must not report a modified file as an unchanged valid document (some changes may make the file unreadable).
6. Verify the detached JSON signature using OpenSSL below. Modify one byte of a copy and verify again; expect a nonzero exit status. Do not change the original files.
7. As a representative, verify downloads are allowed but signing is not. As an outsider, verify access is denied. Revoke an active version as authorized and check application verification reports revoked. Offline cryptographic validity alone does not reflect this revocation.

## 4. Offline JSON verification

Use the actual extracted filenames and the authenticated public test certificate. Pin the signer with `-nointern -certfile` and trust the pinned certificate explicitly; do not use `-noverify` or disable signature checking. The `-purpose any` option avoids the S/MIME-specific purpose check for this document-signing certificate.

```sh
openssl cms -verify -binary -inform DER \
  -in report.json.p7s -content report.json \
  -nointern -certfile aligo-test.cert.pem \
  -CAfile aligo-test.cert.pem -purpose any -out verified.json
```

The command must exit 0 and print `CMS Verification successful`. A one-byte change to the JSON must result in failure. Keep the original PDF, JSON and detached signature together with the certificate fingerprint and public certificate. The automated backend tests cover exact-byte verification, persistence, access control and compatibility.
