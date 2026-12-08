"""User accounts: sign up and log in. Passwords are never stored, only a salted scrypt hash.

scrypt is a password-hashing function built into Python (hashlib). It is deliberately slow and uses a
lot of memory, so guessing passwords from a stolen database is expensive. A random salt per user means
two people with the same password get different hashes."""
import hashlib
import hmac
import re
import secrets

from travelmate import db

N, R, P = 2 ** 14, 8, 1        # scrypt cost settings (about 16 MB of memory per hash)
SALT_BYTES = 16
USERNAME_PATTERN = re.compile(r"^[a-z0-9_.-]{3,30}$")
MIN_PASSWORD = 8
MAX_PASSWORD = 128


class AuthError(Exception):
    """A readable reason why sign-up or log-in failed."""


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SALT_BYTES)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P, dklen=32)
    return f"scrypt${N}${R}${P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        name, n, r, p, salt, digest = stored.split("$")
        if name != "scrypt":
            return False
        test = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p),
                              dklen=len(bytes.fromhex(digest)))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(test.hex(), digest)     # same time whether it matches early or late


def _clean_username(username: str) -> str:
    return (username or "").strip().lower()


def sign_up(username: str, password: str, password_again: str) -> dict:
    """Create an account. Returns {"id", "username"}; raises AuthError with a readable reason."""
    username = _clean_username(username)
    if not USERNAME_PATTERN.match(username):
        raise AuthError("Username: 3 to 30 characters, using letters, numbers, dots, dashes or underscores.")
    if len(password or "") < MIN_PASSWORD:
        raise AuthError(f"Password: at least {MIN_PASSWORD} characters.")
    if len(password) > MAX_PASSWORD:
        raise AuthError(f"Password: at most {MAX_PASSWORD} characters.")
    if password != password_again:
        raise AuthError("The two passwords don't match.")
    if password.lower() == username:
        raise AuthError("Please don't use your username as your password.")
    try:
        user_id = db.add_user(username, hash_password(password))
    except db.DuplicateError:
        raise AuthError("That username is taken. Please choose another.")
    return {"id": user_id, "username": username}


def log_in(username: str, password: str) -> dict:
    """Check a username and password. The error never says which of the two was wrong."""
    user = db.find_user(_clean_username(username))
    if user is None:
        verify_password(password or "", _DUMMY_HASH)    # spend the same time, so timing reveals nothing
        raise AuthError("Wrong username or password.")
    if not verify_password(password or "", user["password_hash"]):
        raise AuthError("Wrong username or password.")
    return {"id": user["id"], "username": user["username"]}


_DUMMY_HASH = hash_password(secrets.token_hex(8))
