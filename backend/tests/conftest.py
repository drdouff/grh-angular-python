import os
import tempfile

import pytest

os.environ["GRH_DATA_DIR"] = tempfile.mkdtemp()
os.environ["GRH_REPORTS_DIR"] = tempfile.mkdtemp()
os.environ["GRH_NO_OPEN"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

ADMIN = {"username": "admin", "password": "MotDePasse2026", "full_name": "Administrateur Test"}


@pytest.fixture(scope="session")
def client():
    from app.main import app
    with TestClient(app) as c:
        if c.get("/api/auth/status").json()["needs_setup"]:
            assert c.post("/api/auth/setup", json=ADMIN).status_code == 200
        else:
            assert c.post("/api/auth/login", json={"username": "admin", "password": ADMIN["password"]}).status_code == 200
        yield c


def login_as(role: str, client) -> TestClient:
    """Crée un utilisateur du rôle donné (via l'admin) et retourne un client connecté avec ce compte."""
    from app.main import app
    name = f"user-{role.lower()}"
    client.post("/api/users", json={"username": name, "password": "AutreMotDePasse1", "full_name": role, "role": role})
    other = TestClient(app)
    assert other.post("/api/auth/login", json={"username": name, "password": "AutreMotDePasse1"}).status_code == 200
    return other
