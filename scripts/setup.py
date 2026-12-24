"""Generate local-only credentials and TLS certificates. Requires cryptography."""
import argparse
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from pathlib import Path
import os
import secrets

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

parser = argparse.ArgumentParser()
parser.add_argument("--lan", help="Private IPv4 address of this computer")
parser.add_argument("--renew", action="store_true")
args = parser.parse_args()
lan = ip_address(args.lan) if args.lan else None
if lan and (lan.version != 4 or not lan.is_private or lan.is_loopback or lan.is_unspecified):
    parser.error("Use a private LAN IPv4 address")
os.chdir(Path(__file__).resolve().parents[1])
os.umask(0o077)
env = Path(".env")
folder = Path(".local")
values = dict(line.split("=", 1) for line in env.read_text().splitlines()
              if "=" in line and not line.startswith("#")) if env.exists() else {}
names = ("POSTGRES_PASSWORD", "MYCOINS_SETUP_TOKEN", "MYCOINS_APP_PASSWORD",
         "MYCOINS_DATA_KEY", "MYCOINS_BACKUP_KEY")
if folder.exists() and any(not values.get(k) for k in names):
    raise SystemExit("Missing credentials. Restore your original .env first.")
if any(k in values and not values[k] for k in names):
    raise SystemExit("Remove blank entries or supply the original values.")
with env.open("a", encoding="utf-8") as out:
    for k in names:
        if k not in values:
            print("\n" + k + "=" + secrets.token_hex(32), file=out)
    if lan and "MYCOINS_LAN_IP" not in values and (folder / "ca.crt").exists() and not args.renew:
        raise SystemExit("Use --renew when adding a LAN address.")
    if lan and "MYCOINS_LAN_IP" not in values:
        print("\nMYCOINS_LAN_IP=" + str(lan), file=out)
    if lan and values.get("MYCOINS_LAN_IP", str(lan)) != str(lan):
        raise SystemExit("Update MYCOINS_LAN_IP in .env before renewing.")
if not lan and values.get("MYCOINS_LAN_IP"):
    lan = ip_address(values["MYCOINS_LAN_IP"])
if (folder / "ca.crt").exists() and not args.renew:
    raise SystemExit("Existing certificates kept. Use --renew to replace them.")
folder.mkdir(mode=0o700, exist_ok=True)
now = datetime.now(timezone.utc)
issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "MyCoins Local CA")])
ca_key = ec.generate_private_key(ec.SECP256R1())


def certificate(name, key, hosts=None):
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(issuer)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=365))
            .add_extension(x509.BasicConstraints(ca=hosts is None, path_length=None if hosts else 0), True))
    if hosts:
        cert = cert.add_extension(x509.SubjectAlternativeName(hosts), False)
        cert = cert.add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
    else:
        cert = cert.add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), True)
    return cert.sign(ca_key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM)


for service in ("db", "backend", "frontend"):
    hosts = [x509.DNSName(service), x509.DNSName("localhost"), x509.IPAddress(ip_address("127.0.0.1"))]
    if service == "frontend" and lan:
        hosts.append(x509.IPAddress(lan))
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, service)])
    (folder / (service + ".key")).write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    (folder / (service + ".crt")).write_bytes(certificate(name, key, hosts))
(folder / "ca.crt").write_bytes(certificate(issuer, ca_key))
print("Local credentials and certificates ready. Keep .env and .local private.")
for item in (*folder.glob("*.crt"), folder / "backend.key"):
    item.chmod(0o644)  # Parent directory remains private, leaf readable by container user.
