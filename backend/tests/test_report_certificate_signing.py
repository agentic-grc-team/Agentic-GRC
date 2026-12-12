import asyncio
from datetime import datetime, timedelta, timezone
from io import BytesIO

import pytest
from asn1crypto import cms
from asn1crypto import x509 as asn1_x509
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign.validation import validate_pdf_signature
from pyhanko.sign.validation.generic_cms import async_validate_detached_cms
from pyhanko.sign.validation.status import SignatureCoverageLevel
from pyhanko_certvalidator import ValidationContext
from reportlab.pdfgen import canvas

from app.services.report_certificate_signing import (
    load_report_certificate,
    sign_report_json,
    sign_report_pdf,
)


@pytest.fixture
def bundle(tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Aligo Test")])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=True,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(key, hashes.SHA256())
    )
    password = b"fixture-only-password"
    path = tmp_path / "aligo-test.p12"
    path.write_bytes(
        pkcs12.serialize_key_and_certificates(
            b"Aligo Test", key, cert, None,
            serialization.BestAvailableEncryption(password),
        )
    )
    return path, password


def _trust(material):
    cert = asn1_x509.Certificate.load(
        material.certificate.public_bytes(serialization.Encoding.DER)
    )
    return ValidationContext(trust_roots=[cert], allow_fetching=False)


def _pdf_status(pdf_bytes, material):
    reader = PdfFileReader(BytesIO(pdf_bytes))
    assert len(reader.embedded_signatures) == 1
    return validate_pdf_signature(
        reader.embedded_signatures[0], signer_validation_context=_trust(material)
    )


def _json_status(json_bytes, signature, material):
    signed_data = cms.ContentInfo.load(signature)["content"]
    assert signed_data["encap_content_info"]["content"].native is None
    return asyncio.run(
        async_validate_detached_cms(
            json_bytes, signed_data, signer_validation_context=_trust(material)
        )
    )


def test_pades_covers_pdf_and_detects_single_byte_change(bundle):
    material = load_report_certificate(*bundle)
    output = BytesIO()
    document = canvas.Canvas(output, pageCompression=0)
    document.drawString(72, 720, "APPROVAL_MARKER")
    document.save()
    signed = sign_report_pdf(output.getvalue(), material)
    status = _pdf_status(signed, material)
    assert status.bottom_line
    assert status.coverage == SignatureCoverageLevel.ENTIRE_FILE
    assert status.signing_cert.dump() == material.certificate.public_bytes(serialization.Encoding.DER)
    assert b"APPROVAL_MARKER" in signed
    changed = signed.replace(b"APPROVAL_MARKER", b"BPPROVAL_MARKER", 1)
    assert len(changed) == len(signed)
    assert not _pdf_status(changed, material).bottom_line


def test_detached_cms_detects_single_byte_change(bundle):
    material = load_report_certificate(*bundle)
    data = b'{"approved":true,"version":1}\n'
    signature = sign_report_json(data, material)
    status = _json_status(data, signature, material)
    assert status.bottom_line
    assert status.signing_cert.dump() == material.certificate.public_bytes(serialization.Encoding.DER)
    changed = data.replace(b"1", b"2", 1)
    assert len(changed) == len(data)
    assert not _json_status(changed, signature, material).bottom_line


def test_wrong_password_and_missing_file_fail_closed(bundle):
    path, password = bundle
    with pytest.raises(ValueError, match="Unable to load"):
        load_report_certificate(path, b"wrong-password")
    with pytest.raises(ValueError, match="Unable to load"):
        load_report_certificate(path.with_name("missing.p12"), password)
    with pytest.raises(ValueError, match="must not be empty"):
        load_report_certificate(path, b"")
