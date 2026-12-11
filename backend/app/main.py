import sqlite3
import sys
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Literal, Optional

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

import os
from datetime import datetime, timedelta

from . import auth, db, reports, updater
from .version import __version__

BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
STATIC = BASE / "static"

STATUTS = ["Actif", "Suspendu", "Démissionnaire", "Licencié", "Retraité", "Archivé"]
TYPES_CONGE = ["Congé annuel", "Congé maladie", "Permission", "Autre"]

@asynccontextmanager
async def lifespan(_app):
    db.init_db()
    yield


app = FastAPI(title="GRH", version=__version__, lifespan=lifespan)


@app.middleware("http")
async def require_login(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/") and path not in auth.PUBLIC:
        conn = db.connect()
        try:
            user = auth.user_from_token(conn, request.cookies.get(auth.COOKIE))
        finally:
            conn.close()
        if not user:
            return JSONResponse({"detail": "Session expirée. Reconnectez-vous."}, status_code=401)
        if not auth.allowed(user["role"], request.method, path):
            return JSONResponse({"detail": "Vous n'avez pas le droit d'effectuer cette action."}, status_code=403)
        request.state.user = user
    return await call_next(request)


def rows(cur) -> list[dict]:
    return [dict(r) for r in cur.fetchall()]


def jours_ouvres(d1: date, d2: date) -> int:
    n, d = 0, d1
    while d <= d2:
        if d.weekday() < 5:
            n += 1
        d += timedelta(days=1)
    return n


# ───────── Modèles ─────────
class EmployeeIn(BaseModel):
    nom: str = Field(min_length=1)
    prenom: str = Field(min_length=1)
    sexe: Optional[Literal["M", "F"]] = None
    date_naissance: Optional[date] = None
    telephone: Optional[str] = None
    email: Optional[str] = None
    adresse: Optional[str] = None
    poste: Optional[str] = None
    service: Optional[str] = None
    date_embauche: Optional[date] = None
    salaire_base: float = Field(default=0, ge=0)
    statut: str = "Actif"

    @field_validator("statut")
    @classmethod
    def _statut(cls, v):
        if v not in STATUTS:
            raise ValueError("Statut invalide")
        return v

    @field_validator("*", mode="before")
    @classmethod
    def _blank(cls, v):
        return None if v == "" else v


class ContractIn(BaseModel):
    employee_id: int
    type: str = Field(min_length=1)
    date_debut: date
    date_fin: Optional[date] = None
    notes: Optional[str] = None

    @field_validator("date_fin", "notes", mode="before")
    @classmethod
    def _blank(cls, v):
        return None if v == "" else v


class LeaveIn(BaseModel):
    employee_id: int
    type: str = Field(min_length=1)
    date_debut: date
    date_fin: date
    motif: Optional[str] = None


class Decision(BaseModel):
    statut: Literal["Accepté", "Refusé", "En attente"]


def _dump(m: BaseModel) -> dict:
    return {k: (v.isoformat() if isinstance(v, date) else v) for k, v in m.model_dump().items()}


def _check_employee(conn, eid: int):
    if not conn.execute("SELECT 1 FROM employees WHERE id=?", (eid,)).fetchone():
        raise HTTPException(404, "Employé introuvable.")


# ───────── Comptes et connexion ─────────
class LoginIn(BaseModel):
    username: str
    password: str


class SetupIn(LoginIn):
    full_name: str = Field(min_length=2)


class UserIn(SetupIn):
    role: Literal["ADMIN", "RH", "COMPTABLE", "DIRECTEUR"]


class PasswordIn(BaseModel):
    current: str
    new: str


def _start_session(conn, response: Response, user_id: int):
    token = auth.create_session(conn, user_id)
    response.set_cookie(auth.COOKIE, token, httponly=True, samesite="lax", secure=auth.secure_cookies(), max_age=auth.SESSION_HOURS * 3600)


@app.get("/api/auth/status")
def auth_status(request: Request, conn: sqlite3.Connection = Depends(db.get_db)):
    user = auth.user_from_token(conn, request.cookies.get(auth.COOKIE))
    n = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    return {"needs_setup": n == 0, "user": user, "desktop": os.environ.get("GRH_DESKTOP") == "1"}


@app.post("/api/auth/setup")
def auth_setup(d: SetupIn, response: Response, conn: sqlite3.Connection = Depends(db.get_db)):
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
        raise HTTPException(400, "L'installation initiale est déjà faite.")
    if len(d.username.strip()) < 3:
        raise HTTPException(400, "L'identifiant doit contenir au moins 3 caractères.")
    if (p := auth.password_problem(d.password)):
        raise HTTPException(400, p)
    cur = conn.execute("INSERT INTO users (username, full_name, password_hash, role) VALUES (?,?,?,?)",
                       (d.username.strip().lower(), d.full_name.strip(), auth.hash_password(d.password), "ADMIN"))
    _start_session(conn, response, cur.lastrowid)
    return {"ok": True}


@app.post("/api/auth/login")
def auth_login(d: LoginIn, response: Response, conn: sqlite3.Connection = Depends(db.get_db)):
    generic = HTTPException(401, "Identifiant ou mot de passe incorrect.")
    u = conn.execute("SELECT * FROM users WHERE username=?", (d.username.strip().lower(),)).fetchone()
    if not u:
        auth.verify_password(d.password, "scrypt$00$00")  # temps de réponse comparable
        raise generic
    if not u["active"]:
        raise HTTPException(403, "Ce compte est désactivé.")
    if u["locked_until"] and u["locked_until"] > auth.now().isoformat():
        raise HTTPException(429, "Compte temporairement verrouillé après plusieurs échecs. Réessayez dans quelques minutes.")
    if not auth.verify_password(d.password, u["password_hash"]):
        n = u["failed_attempts"] + 1
        lock = (auth.now() + timedelta(minutes=auth.LOCK_MINUTES)).isoformat() if n >= auth.MAX_ATTEMPTS else None
        conn.execute("UPDATE users SET failed_attempts=?, locked_until=? WHERE id=?", (0 if lock else n, lock, u["id"]))
        conn.commit()
        raise generic
    conn.execute("UPDATE users SET failed_attempts=0, locked_until=NULL WHERE id=?", (u["id"],))
    _start_session(conn, response, u["id"])
    return {"ok": True}


@app.post("/api/auth/logout")
def auth_logout(request: Request, response: Response, conn: sqlite3.Connection = Depends(db.get_db)):
    auth.destroy_session(conn, request.cookies.get(auth.COOKIE))
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


@app.post("/api/auth/password")
def auth_password(d: PasswordIn, request: Request, conn: sqlite3.Connection = Depends(db.get_db)):
    uid = request.state.user["id"]
    row = conn.execute("SELECT password_hash FROM users WHERE id=?", (uid,)).fetchone()
    if not auth.verify_password(d.current, row["password_hash"]):
        raise HTTPException(400, "Mot de passe actuel incorrect.")
    if (p := auth.password_problem(d.new)):
        raise HTTPException(400, p)
    conn.execute("UPDATE users SET password_hash=? WHERE id=?", (auth.hash_password(d.new), uid))
    return {"ok": True}


@app.get("/api/users")
def list_users(conn: sqlite3.Connection = Depends(db.get_db)):
    r = rows(conn.execute("SELECT id, username, full_name, role, active, created_at FROM users ORDER BY username"))
    for x in r:
        x["role_label"] = auth.ROLES[x["role"]]
    return r


@app.post("/api/users", status_code=201)
def create_user(d: UserIn, conn: sqlite3.Connection = Depends(db.get_db)):
    if len(d.username.strip()) < 3:
        raise HTTPException(400, "L'identifiant doit contenir au moins 3 caractères.")
    if (p := auth.password_problem(d.password)):
        raise HTTPException(400, p)
    try:
        cur = conn.execute("INSERT INTO users (username, full_name, password_hash, role) VALUES (?,?,?,?)",
                           (d.username.strip().lower(), d.full_name.strip(), auth.hash_password(d.password), d.role))
    except sqlite3.IntegrityError:
        raise HTTPException(400, "Cet identifiant existe déjà.")
    return {"id": cur.lastrowid}


class ActiveIn(BaseModel):
    active: bool


@app.put("/api/users/{uid}/active")
def set_user_active(uid: int, d: ActiveIn, request: Request, conn: sqlite3.Connection = Depends(db.get_db)):
    if uid == request.state.user["id"]:
        raise HTTPException(400, "Vous ne pouvez pas désactiver votre propre compte.")
    conn.execute("UPDATE users SET active=? WHERE id=?", (int(d.active), uid))
    if not d.active:
        conn.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
    return {"ok": True}


# ───────── Employés ─────────
@app.get("/api/employees")
def list_employees(q: str = "", statut: str = "", conn: sqlite3.Connection = Depends(db.get_db)):
    sql, args = "SELECT * FROM employees WHERE 1=1", []
    if statut:
        sql += " AND statut=?"; args.append(statut)
    else:
        sql += " AND statut!='Archivé'"
    if q.strip():
        sql += " AND (nom LIKE ? OR prenom LIKE ? OR matricule LIKE ? OR poste LIKE ? OR service LIKE ? OR email LIKE ?)"
        args += [f"%{q.strip()}%"] * 6
    return rows(conn.execute(sql + " ORDER BY nom, prenom", args))


@app.post("/api/employees", status_code=201)
def create_employee(e: EmployeeIn, conn: sqlite3.Connection = Depends(db.get_db)):
    conn.execute("UPDATE counters SET value = value + 1 WHERE key='employee'")
    n = conn.execute("SELECT value FROM counters WHERE key='employee'").fetchone()[0]
    matricule = f"EMP-{date.today().year}-{n:04d}"
    d = _dump(e)
    cols = ",".join(d)
    cur = conn.execute(f"INSERT INTO employees (matricule,{cols}) VALUES (?,{','.join('?' * len(d))})", [matricule, *d.values()])
    return {"id": cur.lastrowid, "matricule": matricule}


@app.put("/api/employees/{eid}")
def update_employee(eid: int, e: EmployeeIn, conn: sqlite3.Connection = Depends(db.get_db)):
    _check_employee(conn, eid)
    d = _dump(e)
    conn.execute(f"UPDATE employees SET {','.join(f'{k}=?' for k in d)} WHERE id=?", [*d.values(), eid])
    return {"ok": True}


@app.delete("/api/employees/{eid}")
def delete_employee(eid: int, conn: sqlite3.Connection = Depends(db.get_db)):
    row = conn.execute("SELECT statut FROM employees WHERE id=?", (eid,)).fetchone()
    if not row:
        raise HTTPException(404, "Employé introuvable.")
    if row["statut"] != "Archivé":
        raise HTTPException(400, "Archivez d'abord le dossier avant de le supprimer définitivement.")
    conn.execute("DELETE FROM employees WHERE id=?", (eid,))
    return {"ok": True}


# ───────── Contrats ─────────
@app.get("/api/contracts")
def list_contracts(conn: sqlite3.Connection = Depends(db.get_db)):
    return rows(conn.execute(
        "SELECT c.*, e.nom, e.prenom, e.matricule FROM contracts c JOIN employees e ON e.id=c.employee_id "
        "ORDER BY (c.date_fin IS NULL), c.date_fin"))


@app.post("/api/contracts", status_code=201)
def create_contract(c: ContractIn, conn: sqlite3.Connection = Depends(db.get_db)):
    _check_employee(conn, c.employee_id)
    if c.date_fin and c.date_fin < c.date_debut:
        raise HTTPException(400, "La date de fin précède la date de début.")
    d = _dump(c)
    cur = conn.execute(f"INSERT INTO contracts ({','.join(d)}) VALUES ({','.join('?' * len(d))})", list(d.values()))
    return {"id": cur.lastrowid}


@app.delete("/api/contracts/{cid}")
def delete_contract(cid: int, conn: sqlite3.Connection = Depends(db.get_db)):
    conn.execute("DELETE FROM contracts WHERE id=?", (cid,))
    return {"ok": True}


# ───────── Congés ─────────
@app.get("/api/leaves")
def list_leaves(conn: sqlite3.Connection = Depends(db.get_db)):
    return rows(conn.execute(
        "SELECT l.*, e.nom, e.prenom, e.matricule FROM leaves l JOIN employees e ON e.id=l.employee_id "
        "ORDER BY l.date_debut DESC"))


@app.post("/api/leaves", status_code=201)
def create_leave(l: LeaveIn, conn: sqlite3.Connection = Depends(db.get_db)):
    _check_employee(conn, l.employee_id)
    if l.date_fin < l.date_debut:
        raise HTTPException(400, "La date de retour précède la date de départ.")
    d = _dump(l)
    d["jours"] = jours_ouvres(l.date_debut, l.date_fin)
    cur = conn.execute(f"INSERT INTO leaves ({','.join(d)}) VALUES ({','.join('?' * len(d))})", list(d.values()))
    return {"id": cur.lastrowid, "jours": d["jours"]}


@app.put("/api/leaves/{lid}/decision")
def decide_leave(lid: int, dec: Decision, conn: sqlite3.Connection = Depends(db.get_db)):
    cur = conn.execute("UPDATE leaves SET statut=? WHERE id=?", (dec.statut, lid))
    if cur.rowcount == 0:
        raise HTTPException(404, "Demande introuvable.")
    return {"ok": True}


@app.delete("/api/leaves/{lid}")
def delete_leave(lid: int, conn: sqlite3.Connection = Depends(db.get_db)):
    conn.execute("DELETE FROM leaves WHERE id=?", (lid,))
    return {"ok": True}


# ───────── Tableau de bord ─────────
@app.get("/api/dashboard")
def dashboard(conn: sqlite3.Connection = Depends(db.get_db)):
    today = date.today().isoformat()
    soon = (date.today() + timedelta(days=30)).isoformat()
    one = lambda sql, *a: conn.execute(sql, a).fetchone()[0]  # noqa: E731
    return {
        "total": one("SELECT COUNT(*) FROM employees WHERE statut!='Archivé'"),
        "actifs": one("SELECT COUNT(*) FROM employees WHERE statut='Actif'"),
        "en_conge": one("SELECT COUNT(DISTINCT employee_id) FROM leaves WHERE statut='Accepté' AND date_debut<=? AND date_fin>=?", today, today),
        "nouveaux": one("SELECT COUNT(*) FROM employees WHERE statut!='Archivé' AND date_embauche>=?", (date.today() - timedelta(days=30)).isoformat()),
        "contrats_expirant": one("SELECT COUNT(*) FROM contracts c JOIN employees e ON e.id=c.employee_id WHERE e.statut!='Archivé' AND c.date_fin BETWEEN ? AND ?", today, soon),
        "demandes_attente": one("SELECT COUNT(*) FROM leaves WHERE statut='En attente'"),
        "par_service": rows(conn.execute(
            "SELECT COALESCE(service,'Non affecté') AS service, COUNT(*) AS n FROM employees WHERE statut!='Archivé' GROUP BY 1 ORDER BY n DESC")),
        "alertes": rows(conn.execute(
            "SELECT c.type, c.date_fin, e.nom, e.prenom, e.matricule FROM contracts c JOIN employees e ON e.id=c.employee_id "
            "WHERE e.statut!='Archivé' AND c.date_fin IS NOT NULL AND c.date_fin<=? ORDER BY c.date_fin", (soon,))),
    }


# ───────── Rapports Excel / PDF ─────────
def _check_report(name: str, fmt: str):
    if name not in reports.REPORTS or fmt not in ("xlsx", "pdf"):
        raise HTTPException(404, "Rapport inconnu.")


@app.get("/api/reports")
def list_reports():
    return [{"id": k, "titre": v} for k, v in reports.REPORTS.items()]


@app.get("/api/reports/{name}.{fmt}")
def download_report(name: str, fmt: str, conn: sqlite3.Connection = Depends(db.get_db)):
    _check_report(name, fmt)
    filename, content, media = reports.render(name, fmt, conn)
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.post("/api/reports/{name}.{fmt}/save")
def save_report(name: str, fmt: str, conn: sqlite3.Connection = Depends(db.get_db)):
    """Enregistre le rapport dans Documents/GRH/Rapports et l'ouvre avec le logiciel par défaut."""
    _check_report(name, fmt)
    filename, content, _ = reports.render(name, fmt, conn)
    path = reports.reports_dir() / filename
    path.write_bytes(content)
    try:
        reports.open_file(path)
    except OSError:
        pass
    return {"fichier": str(path)}


# ───────── Version, mise à jour, sauvegarde ─────────
@app.get("/api/version")
def version():
    return {"version": __version__}


@app.get("/api/update/check")
def update_check():
    try:
        info = updater.check()
    except RuntimeError as e:
        raise HTTPException(502, str(e))
    return {k: v for k, v in info.items() if not k.startswith("_")}


@app.post("/api/update/install")
def update_install():
    try:
        return updater.install()
    except RuntimeError as e:
        raise HTTPException(400, str(e))


@app.post("/api/backup")
def make_backup():
    p = db.backup("manuelle")
    return {"fichier": str(p)}


# ───────── Interface Angular ─────────
if STATIC.exists():

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = (STATIC / path).resolve()
        if path and f.is_file() and STATIC.resolve() in f.parents:
            return FileResponse(f)
        return FileResponse(STATIC / "index.html")
