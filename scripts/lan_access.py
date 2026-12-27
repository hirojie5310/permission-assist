"""Private IPv4 LAN access and HTTPS certificates for the browser interface."""
from __future__ import annotations

import base64
import ipaddress
import secrets
import ssl
from datetime import datetime, timedelta, timezone
from pathlib import Path

PRIVATE = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def interface(value):
    lan = ipaddress.IPv4Interface(value)
    if (not any(lan.network.subnet_of(block) for block in PRIVATE)
            or lan.ip in (lan.network.network_address, lan.network.broadcast_address)):
        raise ValueError("LAN のプライベート IPv4 とプレフィックスを指定してください（例 192.168.1.10/24）。")
    return lan


def credentials(password):
    return "Basic " + base64.b64encode(("rag:" + password).encode()).decode("ascii")


def issue(directory, ip):
    # Discard the CA key after signing this single server certificate.
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    now = datetime.now(timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    key = ec.generate_private_key(ec.SECP256R1())
    issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Permission Assist {ip} {secrets.token_hex(4)}")])

    def builder(name, public_key, ca):
        return (x509.CertificateBuilder().subject_name(name).issuer_name(issuer)
                .public_key(public_key).serial_number(x509.random_serial_number())
                .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=180))
                .add_extension(x509.BasicConstraints(ca=ca, path_length=0 if ca else None), critical=True)
                .add_extension(x509.KeyUsage(True, False, False, False, False, ca, ca, False, False), critical=True)
                .add_extension(x509.SubjectKeyIdentifier.from_public_key(public_key), critical=False)
                .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False))

    ca = builder(issuer, ca_key.public_key(), True).sign(ca_key, hashes.SHA256())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, str(ip))])
    cert = (builder(name, key.public_key(), False)
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip)]), critical=False)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(ca_key, hashes.SHA256()))
    directory.mkdir(mode=0o700, parents=True)
    pem = serialization.Encoding.PEM
    (directory / "server.key").write_bytes(key.private_bytes(
        pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    (directory / "server.pem").write_bytes(cert.public_bytes(pem))
    (directory / "ca.cer").write_bytes(ca.public_bytes(serialization.Encoding.DER))


def tls_context(directory: Path, ip):
    from cryptography import x509

    if not directory.exists():
        issue(directory, ip)
    cert = x509.load_pem_x509_certificate((directory / "server.pem").read_bytes())
    if datetime.now(timezone.utc) >= cert.not_valid_after_utc:
        raise ValueError(f"証明書の期限切れです。README の更新手順を確認してください。{directory}")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(directory / "server.pem", directory / "server.key")
    return context
