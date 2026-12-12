"""Certificate-based signing primitives for finalized reports (AGRC-279)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

from asn1crypto import keys
from asn1crypto import x509 as asn1_x509
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12, pkcs7
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.sign import fields, signers
from pyhanko_certvalidator.registry import SimpleCertificateStore


@dataclass(frozen=True, repr=False)
class ReportCertificate:
    private_key: rsa.RSAPrivateKey
    certificate: x509.Certificate
    chain: tuple[x509.Certificate, ...]

    @property
    def fingerprint(self) -> str:
        return self.certificate.fingerprint(hashes.SHA256()).hex()


def load_report_certificate(path: Path, password: bytes) -> ReportCertificate:
    """Load one deployment-owned PKCS#12 bundle, without logging key material."""
    if not password:
        raise ValueError("Report certificate password must not be empty.")
    try:
        key, cert, chain = pkcs12.load_key_and_certificates(path.read_bytes(), password)
    except (OSError, ValueError, TypeError) as exc:
        raise ValueError("Unable to load report signing certificate.") from exc
    if not isinstance(key, rsa.RSAPrivateKey) or cert is None or key.key_size < 2048:
        raise ValueError("Report signing requires an RSA certificate of at least 2048 bits.")
    public = cert.public_key()
    if not isinstance(public, rsa.RSAPublicKey) or public.public_numbers() != key.public_key().public_numbers():
        raise ValueError("Report signing certificate and private key do not match.")
    now = datetime.now(timezone.utc)
    if not cert.not_valid_before_utc <= now < cert.not_valid_after_utc:
        raise ValueError("Report signing certificate is not currently valid.")
    try:
        usage = cert.extensions.get_extension_for_class(x509.KeyUsage).value
    except x509.ExtensionNotFound as exc:
        raise ValueError("Report signing certificate must declare signing key usage.") from exc
    if not usage.digital_signature or not usage.content_commitment:
        raise ValueError("Report certificate must permit digital signature and content commitment.")
    return ReportCertificate(key, cert, tuple(chain or ()))


def sign_report_pdf(pdf_bytes: bytes, material: ReportCertificate) -> bytes:
    """Embed a certification signature using the PAdES baseline B profile."""
    cert = asn1_x509.Certificate.load(material.certificate.public_bytes(serialization.Encoding.DER))
    key = keys.PrivateKeyInfo.load(
        material.private_key.private_bytes(
            serialization.Encoding.DER,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    registry = SimpleCertificateStore()
    registry.register_multiple(
        asn1_x509.Certificate.load(item.public_bytes(serialization.Encoding.DER))
        for item in material.chain
    )
    signer = signers.SimpleSigner(signing_cert=cert, signing_key=key, cert_registry=registry)
    metadata = signers.PdfSignatureMetadata(
        field_name="AligoReportSignature",
        md_algorithm="sha256",
        subfilter=fields.SigSeedSubFilter.PADES,
        certify=True,
        docmdp_permissions=fields.MDPPerm.NO_CHANGES,
        reason="Approved assessment report",
    )
    output = BytesIO()
    signers.PdfSigner(metadata, signer=signer).sign_pdf(
        IncrementalPdfFileWriter(BytesIO(pdf_bytes)), output=output
    )
    return output.getvalue()


def sign_report_json(json_bytes: bytes, material: ReportCertificate) -> bytes:
    """Return a DER detached CMS signature over the exact exported JSON bytes."""
    builder = pkcs7.PKCS7SignatureBuilder().set_data(json_bytes).add_signer(
        material.certificate, material.private_key, hashes.SHA256()
    )
    for cert in material.chain:
        builder = builder.add_certificate(cert)
    return builder.sign(
        serialization.Encoding.DER,
        [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.Binary],
    )
