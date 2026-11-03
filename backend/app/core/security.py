import re
import secrets
import string

PASSWORD_ALPHABET = string.ascii_lowercase + string.digits


def generate_hotspot_password() -> str:
    """Generate exactly six characters using the OS cryptographic RNG."""
    return "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(6))


def is_valid_hotspot_password(password: str) -> bool:
    return re.fullmatch(r"[a-z0-9]{6}", password) is not None
