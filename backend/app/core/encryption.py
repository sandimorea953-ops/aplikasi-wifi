from cryptography.fernet import Fernet

from app.core.security import is_valid_hotspot_password


def encrypt_password(password: str, key: str) -> str:
    if not is_valid_hotspot_password(password):
        raise ValueError("Invalid hotspot password format")
    return Fernet(key.encode("ascii")).encrypt(password.encode("ascii")).decode("ascii")
