"""Self-signed HTTPS for the LAN.

Browsers only allow Web Serial and Web Bluetooth (how the web app talks to the amp) on HTTPS pages,
so the server always serves HTTPS. On first start it creates, in CERT_DIR (a volume, so they survive
updates):

- ca.pem / ca.key: a small certificate authority, valid 10 years. Install ca.pem once as trusted on
  each device (served at /ca.pem) and the browser stops warning.
- server.pem / server.key: the server's certificate, signed by that CA, for localhost, the container's
  hostname and every name or IP in TLS_HOSTS (e.g. "192.168.1.20,tower.local,amp.home"). It's
  re-issued whenever TLS_HOSTS changes or it gets close to expiry, without touching the CA.

Set TLS_CERT and TLS_KEY to use certificates of your own instead.
"""
from __future__ import annotations

import datetime as dt
import ipaddress
import logging
import os
import socket
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

log = logging.getLogger("pocket_amp.tls")

LEAF_DAYS = 397          # browsers refuse server certificates valid for longer than ~13 months
CA_DAYS = 3650


def hosts() -> list[str]:
    names = ["localhost", "127.0.0.1", socket.gethostname()]
    names += [h.strip() for h in os.environ.get("TLS_HOSTS", "").split(",") if h.strip()]
    out: list[str] = []
    for n in names:
        if n and n not in out:
            out.append(n)
    return out


def ensure_certificates(cert_dir: str | os.PathLike) -> tuple[Path, Path, Path]:
    """Returns (server cert, server key, CA cert), creating what's missing."""
    d = Path(cert_dir)
    d.mkdir(parents=True, exist_ok=True)
    ca_cert_p, ca_key_p = d / "ca.pem", d / "ca.key"
    cert_p, key_p = d / "server.pem", d / "server.key"

    if ca_cert_p.exists() and ca_key_p.exists():
        ca_key = serialization.load_pem_private_key(ca_key_p.read_bytes(), password=None)
        ca_cert = x509.load_pem_x509_certificate(ca_cert_p.read_bytes())
    else:
        ca_key, ca_cert = _make_ca()
        _write_key(ca_key_p, ca_key)
        ca_cert_p.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))
        log.info("created a new local CA in %s", ca_cert_p)

    wanted = hosts()
    if not _leaf_ok(cert_p, key_p, ca_cert, wanted):
        key = ec.generate_private_key(ec.SECP256R1())
        cert = _make_leaf(key, ca_key, ca_cert, wanted)
        _write_key(key_p, key)
        cert_p.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + ca_cert.public_bytes(serialization.Encoding.PEM))
        log.info("issued server certificate for %s", ", ".join(wanted))
    return cert_p, key_p, ca_cert_p


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _write_key(path: Path, key) -> None:
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))
    try:
        path.chmod(0o600)
    except OSError:
        pass


def _make_ca():
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Pocket amp local CA"),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Pocket amp (self-signed)")])
    ski = x509.SubjectKeyIdentifier.from_public_key(key.public_key())
    cert = (x509.CertificateBuilder()
            .subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(_now() - dt.timedelta(days=1))
            .not_valid_after(_now() + dt.timedelta(days=CA_DAYS))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True,
                                         content_commitment=False, key_encipherment=False, data_encipherment=False,
                                         key_agreement=False, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(ski, critical=False)
            .sign(key, hashes.SHA256()))
    return key, cert


def _san(names: list[str]) -> x509.SubjectAlternativeName:
    entries: list[x509.GeneralName] = []
    for n in names:
        try:
            entries.append(x509.IPAddress(ipaddress.ip_address(n)))
        except ValueError:
            entries.append(x509.DNSName(n))
    return x509.SubjectAlternativeName(entries)


def _make_leaf(key, ca_key, ca_cert, names: list[str]):
    return (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, names[-1])]))
            .issuer_name(ca_cert.subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(_now() - dt.timedelta(days=1))
            .not_valid_after(_now() + dt.timedelta(days=LEAF_DAYS))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(_san(names), critical=False)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))


def _leaf_ok(cert_p: Path, key_p: Path, ca_cert, names: list[str]) -> bool:
    if not (cert_p.exists() and key_p.exists()):
        return False
    try:
        cert = x509.load_pem_x509_certificate(cert_p.read_bytes())
        if cert.issuer != ca_cert.subject:
            return False
        if cert.not_valid_after_utc - _now() < dt.timedelta(days=30):
            return False
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        have = {str(v) for v in san.get_values_for_type(x509.IPAddress)} | set(san.get_values_for_type(x509.DNSName))
        return have == set(names)
    except Exception:
        return False
