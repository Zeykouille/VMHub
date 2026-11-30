"""PKI interne de VMHub : l'autorité de certification (CA) du Server signe les certificats des Agents.

- La **CA** et le **certificat client du Server** sont créés sur le Server, dans `<data>/pki/` (droits 600).
- Chaque **Agent** génère sa clé privée **chez lui** (elle ne quitte jamais l'hyperviseur) et envoie
  seulement une demande de signature (CSR) lors de l'enrôlement.
- Les échanges Server → Agent se font en **TLS mutuel** : l'Agent n'accepte que les clients présentant
  un certificat signé par la CA et marqué « authentification client » (seul le Server en a un).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import ipaddress
import os
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

SERVER_CLIENT_CN = "vmhub-server"
CA_DAYS = 3650
CERT_DAYS = 825


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _write_private(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)


def new_key() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


def key_pem(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )


def cert_pem(cert: x509.Certificate) -> bytes:
    return cert.public_bytes(serialization.Encoding.PEM)


def fingerprint(cert_or_pem: x509.Certificate | bytes) -> str:
    cert = x509.load_pem_x509_certificate(cert_or_pem) if isinstance(cert_or_pem, bytes) else cert_or_pem
    return hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()


def _name(cn: str) -> x509.Name:
    return x509.Name(
        [x509.NameAttribute(NameOID.ORGANIZATION_NAME, "VMHub"), x509.NameAttribute(NameOID.COMMON_NAME, cn)]
    )


class CertificateAuthority:
    """CA du Server, stockée dans `<data>/pki/`."""

    def __init__(self, pki_dir: Path):
        self.dir = Path(pki_dir)
        self.ca_key_path = self.dir / "ca.key"
        self.ca_cert_path = self.dir / "ca.crt"
        self.client_key_path = self.dir / "server-client.key"
        self.client_cert_path = self.dir / "server-client.crt"

    def ensure(self) -> None:
        """Crée la CA et le certificat client du Server s'ils n'existent pas encore."""
        if not self.ca_cert_path.exists():
            key = new_key()
            name = _name("VMHub CA")
            cert = (
                x509.CertificateBuilder()
                .subject_name(name)
                .issuer_name(name)
                .public_key(key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(_now() - dt.timedelta(minutes=5))
                .not_valid_after(_now() + dt.timedelta(days=CA_DAYS))
                .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                .add_extension(
                    x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True
                )
                .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
                .sign(key, hashes.SHA256())
            )
            _write_private(self.ca_key_path, key_pem(key))
            self.ca_cert_path.write_bytes(cert_pem(cert))
        if not self.client_cert_path.exists():
            key = new_key()
            csr = (
                x509.CertificateSigningRequestBuilder().subject_name(_name(SERVER_CLIENT_CN)).sign(key, hashes.SHA256())
            )
            cert = self._sign(csr, client=True, hosts=[])
            _write_private(self.client_key_path, key_pem(key))
            self.client_cert_path.write_bytes(cert_pem(cert))

    def _load(self) -> tuple[ec.EllipticCurvePrivateKey, x509.Certificate]:
        key = serialization.load_pem_private_key(self.ca_key_path.read_bytes(), password=None)
        return key, x509.load_pem_x509_certificate(self.ca_cert_path.read_bytes())

    def _sign(
        self, csr: x509.CertificateSigningRequest, client: bool, hosts: list[str], subject: x509.Name | None = None
    ) -> x509.Certificate:
        ca_key, ca_cert = self._load()
        builder = (
            x509.CertificateBuilder()
            .subject_name(subject or csr.subject)
            .issuer_name(ca_cert.subject)
            .public_key(csr.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(_now() - dt.timedelta(minutes=5))
            .not_valid_after(_now() + dt.timedelta(days=CERT_DAYS))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(True, False, False, False, False, False, False, False, False), critical=True)
            .add_extension(
                x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH if client else ExtendedKeyUsageOID.SERVER_AUTH]),
                critical=False,
            )
            # identifiants de clé : exigés par la vérification stricte (Python 3.13, OpenSSL 3)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(csr.public_key()), critical=False)
        )
        if hosts:
            builder = builder.add_extension(
                x509.SubjectAlternativeName([_general_name(h) for h in hosts]), critical=False
            )
        return builder.sign(ca_key, hashes.SHA256())

    def sign_agent(self, csr_pem: bytes, node_name: str, host: str) -> bytes:
        """Signe la demande d'un Agent : certificat serveur pour `host`, au nom du nœud.

        Le nom du certificat est imposé par le Server, quel que soit le contenu de la CSR.
        """
        csr = x509.load_pem_x509_csr(csr_pem)
        if not csr.is_signature_valid:
            raise ValueError("demande de certificat (CSR) invalide")
        return cert_pem(self._sign(csr, client=False, hosts=[host], subject=_name(f"vmhub-agent-{node_name}")))

    def ca_pem(self) -> bytes:
        return self.ca_cert_path.read_bytes()


def _general_name(host: str) -> x509.GeneralName:
    try:
        return x509.IPAddress(ipaddress.ip_address(host))
    except ValueError:
        return x509.DNSName(host)


def new_agent_csr(node_name: str) -> tuple[bytes, bytes]:
    """Côté Agent : génère la clé privée (gardée localement) et la demande de signature."""
    key = new_key()
    csr = (
        x509.CertificateSigningRequestBuilder()
        .subject_name(_name(f"vmhub-agent-{node_name}"))
        .sign(key, hashes.SHA256())
    )
    return key_pem(key), csr.public_bytes(serialization.Encoding.PEM)


def write_private(path: Path, data: bytes) -> None:
    _write_private(Path(path), data)
