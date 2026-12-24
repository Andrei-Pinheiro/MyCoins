"""Create an encrypted dump, verify it or restore into a new database only."""
import argparse
import base64
from datetime import datetime, timezone
import os
from pathlib import Path
import secrets
import subprocess

from cryptography.fernet import Fernet

parser = argparse.ArgumentParser()
mode = parser.add_mutually_exclusive_group()
mode.add_argument("--verify", type=Path)
mode.add_argument("--restore", type=Path)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
os.umask(0o077)
env = dict(line.split("=", 1) for line in (root / ".env").read_text().splitlines() if "=" in line)
box = Fernet(base64.urlsafe_b64encode(bytes.fromhex(env["MYCOINS_BACKUP_KEY"])))


def db(*cmd, data=None):
    return subprocess.run(["docker", "compose", "exec", "-T", "db", *cmd],
                          input=data, cwd=root, stdout=subprocess.PIPE, check=True).stdout


source = args.verify or args.restore
if source:
    raw = box.decrypt(source.read_bytes())
    db("pg_restore", "--list", data=raw)
    if args.restore:
        target = "mycoins_restore_" + secrets.token_hex(6)
        db("createdb", "-U", "mycoins", target)
        db("pg_restore", "-U", "mycoins", "--no-owner", "--exit-on-error",
           "--single-transaction", "-d", target, data=raw)
        print("Restored separately:", target)
    else:
        print("Archive integrity verified.")
else:
    raw = db("pg_dump", "-U", "mycoins", "-d", "mycoins", "-Fc")
    db("pg_restore", "--list", data=raw)
    folder = root / "backups"
    folder.mkdir(mode=0o700, exist_ok=True)
    dest = folder / (datetime.now(timezone.utc).strftime("mycoins-%Y%m%d-%H%M%S-")
                     + secrets.token_hex(4) + ".dump.enc")
    with dest.open("xb") as out:
        out.write(box.encrypt(raw))
    if box.decrypt(dest.read_bytes()) != raw:
        raise RuntimeError("Backup verification failed")
    print("Encrypted backup verified:", dest.name)
