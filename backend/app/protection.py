"""Authenticated encryption for private fields."""
import base64
import hmac
import os
from functools import lru_cache

from cryptography.fernet import Fernet
from sqlalchemy import LargeBinary, Text
from sqlalchemy.types import TypeDecorator


@lru_cache
def key():
    raw = bytes.fromhex(os.environ["MYCOINS_DATA_KEY"])
    if len(raw) != 32:
        raise RuntimeError("Chave de dados inválida")
    return raw


def fingerprint(value):
    return hmac.digest(key(), b"lookup:" + value.encode(), "sha256").hex()


@lru_cache
def cipher(purpose):
    derived = hmac.digest(key(), b"field:" + purpose.encode(), "sha256")
    return Fernet(base64.urlsafe_b64encode(derived))


class PrivateText(TypeDecorator):
    impl = Text
    cache_ok = True

    def __init__(self, purpose):
        self.purpose = purpose
        super().__init__()

    def process_bind_param(self, value, dialect):
        return cipher(self.purpose).encrypt(value.encode()).decode() if value is not None else None

    def process_result_value(self, value, dialect):
        return cipher(self.purpose).decrypt(value.encode()).decode() if value is not None else None


class PrivateFile(TypeDecorator):
    impl = LargeBinary
    cache_ok = True

    def __init__(self, purpose):
        self.purpose = purpose
        super().__init__()

    def process_bind_param(self, value, dialect):
        return cipher(self.purpose).encrypt(value) if value is not None else None

    def process_result_value(self, value, dialect):
        return cipher(self.purpose).decrypt(bytes(value)) if value is not None else None
