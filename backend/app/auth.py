"""Authentification par session (cookie) et rôles."""
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

from . import db

COOKIE = "grh_session"
SESSION_HOURS = 12
MAX_ATTEMPTS = 5
LOCK_MINUTES = 15

ROLES = {"ADMIN": "Administrateur", "RH": "Responsable RH", "COMPTABLE": "Comptable", "DIRECTEUR": "Directeur"}
WRITE_ROLES = {"ADMIN", "RH"}
PUBLIC = {"/api/auth/status", "/api/auth/setup", "/api/auth/login", "/api/version"}
ADMIN_ONLY = ("/api/users", "/api/update", "/api/backup")


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1, dklen=64)
    return f"scrypt${salt.hex()}${key.hex()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        algo, salt, key = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1, dklen=64)
        return algo == "scrypt" and hmac.compare_digest(got.hex(), key)
    except ValueError:
        return False


def password_problem(pw: str) -> str | None:
    if len(pw) < 10:
        return "Le mot de passe doit contenir au moins 10 caractères."
    if not any(c.isalpha() for c in pw) or not any(c.isdigit() for c in pw):
        return "Le mot de passe doit contenir des lettres et des chiffres."
    return None


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(conn, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    exp = (now() + timedelta(hours=SESSION_HOURS)).isoformat()
    conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now().isoformat(),))
    conn.execute("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?,?,?)", (_h(token), user_id, exp))
    return token


def destroy_session(conn, token: str | None):
    if token:
        conn.execute("DELETE FROM sessions WHERE token_hash=?", (_h(token),))


def user_from_token(conn, token: str | None) -> dict | None:
    if not token:
        return None
    r = conn.execute(
        "SELECT u.id, u.username, u.full_name, u.role FROM sessions s JOIN users u ON u.id=s.user_id "
        "WHERE s.token_hash=? AND s.expires_at>? AND u.active=1", (_h(token), now().isoformat())).fetchone()
    if not r:
        return None
    d = dict(r)
    d["role_label"] = ROLES[d["role"]]
    return d


def allowed(role: str, method: str, path: str) -> bool:
    if role == "ADMIN":
        return True
    if path.startswith(ADMIN_ONLY):
        return False
    if method in ("GET", "HEAD"):
        return True
    if path in ("/api/auth/logout", "/api/auth/password"):
        return True
    if path.startswith("/api/reports/") and path.endswith("/save"):
        return True
    return role in WRITE_ROLES


def secure_cookies() -> bool:
    return os.environ.get("GRH_SECURE_COOKIES") == "1"
