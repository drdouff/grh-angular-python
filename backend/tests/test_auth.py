from fastapi.testclient import TestClient

from conftest import ADMIN, login_as


def anon():
    from app.main import app
    return TestClient(app)


def test_api_protegee_sans_connexion(client):
    a = anon()
    assert a.get("/api/employees").status_code == 401
    assert a.get("/api/dashboard").status_code == 401
    assert a.post("/api/employees", json={"nom": "A", "prenom": "B"}).status_code == 401
    assert a.get("/api/version").status_code == 200  # public


def test_setup_unique(client):
    r = client.post("/api/auth/setup", json={**ADMIN, "username": "autre"})
    assert r.status_code == 400
    assert client.get("/api/auth/status").json()["user"]["role"] == "ADMIN"


def test_mauvais_mot_de_passe(client):
    r = anon().post("/api/auth/login", json={"username": "admin", "password": "faux"})
    assert r.status_code == 401
    assert anon().post("/api/auth/login", json={"username": "inconnu", "password": "faux"}).status_code == 401


def test_verrouillage_apres_5_echecs(client):
    client.post("/api/users", json={"username": "verrou", "password": "UnMotDePasse12", "full_name": "Verrou", "role": "RH"})
    a = anon()
    for _ in range(5):
        assert a.post("/api/auth/login", json={"username": "verrou", "password": "x"}).status_code == 401
    assert a.post("/api/auth/login", json={"username": "verrou", "password": "UnMotDePasse12"}).status_code == 429


def test_mot_de_passe_faible_refuse(client):
    r = client.post("/api/users", json={"username": "faible", "password": "court", "full_name": "Faible", "role": "RH"})
    assert r.status_code == 400


def test_directeur_lecture_seule(client):
    d = login_as("DIRECTEUR", client)
    assert d.get("/api/employees").status_code == 200
    assert d.post("/api/employees", json={"nom": "A", "prenom": "B"}).status_code == 403
    assert d.get("/api/users").status_code == 403
    assert d.get("/api/reports/personnel.pdf").status_code == 200
    assert d.post("/api/reports/personnel.pdf/save").status_code == 200


def test_rh_ecrit_mais_pas_admin(client):
    rh = login_as("RH", client)
    assert rh.post("/api/employees", json={"nom": "RH", "prenom": "Test"}).status_code == 201
    assert rh.get("/api/users").status_code == 403
    assert rh.post("/api/update/install").status_code == 403


def test_deconnexion_et_desactivation(client):
    c2 = login_as("COMPTABLE", client)
    assert c2.get("/api/employees").status_code == 200
    uid = next(u["id"] for u in client.get("/api/users").json() if u["username"] == "user-comptable")
    client.put(f"/api/users/{uid}/active", json={"active": False})
    assert c2.get("/api/employees").status_code == 401  # session coupée
    c3 = login_as("DIRECTEUR", client)
    c3.post("/api/auth/logout")
    assert c3.get("/api/employees").status_code == 401


def test_changement_mot_de_passe(client):
    c = login_as("RH", client)
    assert c.post("/api/auth/password", json={"current": "mauvais", "new": "NouveauMdp2026"}).status_code == 400
    assert c.post("/api/auth/password", json={"current": "AutreMotDePasse1", "new": "NouveauMdp2026"}).status_code == 200
